from fastapi import APIRouter, HTTPException
from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, joinedload

from .. import schemas, storage, views
from ..access import blocked_ids, get_post, is_blocked, visible_posts, visible_stories
from ..models import Conversation, Media, Member, Message, Post, Reaction, Story, User
from ..paging import Cursor, Db, Viewer, newest
from ..realtime import hub
from .media import claim
from .stories import get_story

router = APIRouter(tags=["Messages"])
MAX_MEMBERS = 32
PREVIEWS = {"image": "Sent a photo", "video": "Sent a video", "post": "Shared a post", "story": "Replied to a story"}


def preview_text(message: Message) -> str:
    return "Message unsent" if message.unsent else message.content or PREVIEWS.get(message.attachment, "")


def member_ids(db: Session, conversation_id: int) -> list[int]:
    return list(db.scalars(select(Member.user_id).where(Member.conversation_id == conversation_id)))


def joined(db: Session, viewer: User, conversation_id: int) -> Conversation:
    row = db.scalar(
        select(Conversation).join(Member, Member.conversation_id == Conversation.id)
        .where(Conversation.id == conversation_id, Member.user_id == viewer.id)
    )
    if row is None:
        raise HTTPException(404, "This chat isn't available.")
    return row


def group_chat(db: Session, viewer: User, conversation_id: int) -> Conversation:
    row = joined(db, viewer, conversation_id)
    if row.direct_key:
        raise HTTPException(400, "That only works in group chats.")
    return row


def announce(db: Session, conversation_id: int, kind: str = "message") -> None:
    hub.push(member_ids(db, conversation_id), {"type": kind, "conversation_id": conversation_id})


def conversation_out(db: Session, viewer: User, rows: list[Conversation]) -> list[schemas.ConversationOut]:
    ids = [c.id for c in rows]
    members: dict[int, list[Member]] = {i: [] for i in ids}
    for m in db.scalars(
        select(Member).options(joinedload(Member.user)).where(Member.conversation_id.in_(ids)).order_by(Member.user_id)
    ):
        members[m.conversation_id].append(m)
    newest_ids = select(func.max(Message.id)).where(Message.conversation_id.in_(ids)).group_by(Message.conversation_id)
    last = {
        m.conversation_id: m
        for m in db.scalars(select(Message).options(joinedload(Message.sender)).where(Message.id.in_(newest_ids)))
    }
    unread = dict(
        db.execute(
            select(Message.conversation_id, func.count())
            .join(Member, and_(Member.conversation_id == Message.conversation_id, Member.user_id == viewer.id))
            .where(Message.conversation_id.in_(ids), Message.id > Member.last_read_id,
                   Message.sender_id != viewer.id, Message.unsent.is_(False))
            .group_by(Message.conversation_id)
        ).all()
    )
    blocked = set(db.scalars(blocked_ids(viewer.id)))
    result = []
    for c in rows:
        message = last.get(c.id)
        others = [m for m in members[c.id] if m.user_id != viewer.id]
        group = c.direct_key is None
        preview = preview_text(message) if message else ""
        if message and message.sender_id == viewer.id:
            preview = f"You: {preview}"
        elif message and group:
            preview = f"{message.sender.username}: {preview}"
        result.append(
            schemas.ConversationOut(
                id=c.id, group=group, title=c.title,
                members=[
                    schemas.MemberOut(user=views.mini(m.user, "self" if m.user_id == viewer.id else "none"), last_read_id=m.last_read_id)
                    for m in members[c.id]
                ],
                preview=preview, last_at=message.created_at if message else c.created_at, unread=unread.get(c.id, 0),
                can_send=bool(others) and (group or others[0].user_id not in blocked),
            )
        )
    return result


def find_people(db: Session, viewer: User, usernames: list[str]) -> list[User]:
    names = {n.lower() for n in usernames} - {viewer.username}
    people = list(db.scalars(select(User).where(User.username.in_(names), User.id.not_in(blocked_ids(viewer.id)))))
    if not names or len(people) != len(names):
        raise HTTPException(404, "One of those accounts isn't available.")
    return people


def add_people(db: Session, conversation_id: int, people: list[User]) -> None:
    rows = [{"conversation_id": conversation_id, "user_id": u.id} for u in people]
    db.execute(insert(Member).values(rows).on_conflict_do_nothing())


@router.get("/conversations", response_model=list[schemas.ConversationOut])
def conversations(db: Db, viewer: Viewer):
    last_at = select(func.max(Message.created_at)).where(Message.conversation_id == Conversation.id).scalar_subquery()
    rows = db.scalars(
        select(Conversation).join(Member, Member.conversation_id == Conversation.id)
        .where(Member.user_id == viewer.id, or_(last_at.is_not(None), Conversation.direct_key.is_(None)))
        .order_by(func.coalesce(last_at, Conversation.created_at).desc()).limit(100)
    ).all()
    return conversation_out(db, viewer, rows)


@router.post("/conversations", response_model=schemas.ConversationOut)
def open_conversation(body: schemas.ConversationCreate, db: Db, viewer: Viewer):
    """One other person opens your existing chat with them. More people starts a group."""
    people = find_people(db, viewer, body.usernames)
    if len(people) == 1:
        low, high = sorted((viewer.id, people[0].id))
        key = f"{low}:{high}"
        db.execute(insert(Conversation).values(direct_key=key).on_conflict_do_nothing())
        row = db.scalar(select(Conversation).where(Conversation.direct_key == key))
    else:
        row = Conversation(title=body.title)
        db.add(row)
        db.flush()
    add_people(db, row.id, [viewer, *people])
    db.commit()
    if len(people) > 1:
        announce(db, row.id)
    return conversation_out(db, viewer, [row])[0]


@router.get("/conversations/{conversation_id}", response_model=schemas.ConversationOut)
def conversation(conversation_id: int, db: Db, viewer: Viewer):
    return conversation_out(db, viewer, [joined(db, viewer, conversation_id)])[0]


@router.patch("/conversations/{conversation_id}", response_model=schemas.ConversationOut)
def rename(conversation_id: int, body: schemas.ConversationUpdate, db: Db, viewer: Viewer):
    row = group_chat(db, viewer, conversation_id)
    row.title = body.title
    db.commit()
    announce(db, row.id)
    return conversation_out(db, viewer, [row])[0]


@router.post("/conversations/{conversation_id}/members", response_model=schemas.ConversationOut)
def add_members(conversation_id: int, body: schemas.MembersAdd, db: Db, viewer: Viewer):
    row = group_chat(db, viewer, conversation_id)
    people = find_people(db, viewer, body.usernames)
    if len({*member_ids(db, row.id), *[p.id for p in people]}) > MAX_MEMBERS:
        raise HTTPException(400, f"Groups can have up to {MAX_MEMBERS} people.")
    add_people(db, row.id, people)
    db.commit()
    announce(db, row.id)
    return conversation_out(db, viewer, [row])[0]


@router.delete("/conversations/{conversation_id}/members/me", status_code=204)
def leave(conversation_id: int, db: Db, viewer: Viewer):
    row = group_chat(db, viewer, conversation_id)
    db.execute(delete(Member).where(Member.conversation_id == row.id, Member.user_id == viewer.id))
    if not member_ids(db, conversation_id):
        db.delete(row)
    db.commit()
    announce(db, conversation_id)


def message_out(db: Session, viewer: User, rows: list[Message]) -> list[schemas.MessageOut]:
    live = [m for m in rows if not m.unsent]
    ids = [m.id for m in live]
    posts = db.scalars(visible_posts(viewer.id).where(Post.id.in_([m.post_id for m in live if m.post_id]))).unique().all()
    shared = {p.id: p for p in views.posts(db, viewer, posts)}
    found = db.scalars(
        visible_stories(viewer.id).where(
            Story.id.in_([m.story_id for m in live if m.story_id]),
            or_(Story.expires_at > views.now(), Story.user_id == viewer.id),
        )
    ).all()
    stories = {s.id: s for s in views.stories(db, viewer, found)}
    reactions: dict[int, list[schemas.ReactionOut]] = {i: [] for i in ids}
    for message_id, emoji, username in db.execute(
        select(Reaction.message_id, Reaction.emoji, User.username)
        .join(User, User.id == Reaction.user_id).where(Reaction.message_id.in_(ids)).order_by(Reaction.user_id)
    ):
        reactions[message_id].append(schemas.ReactionOut(emoji=emoji, username=username))
    reply_ids = [m.reply_to_id for m in live if m.reply_to_id]
    quoted = {m.id: m for m in db.scalars(select(Message).options(joinedload(Message.sender)).where(Message.id.in_(reply_ids)))}
    result = []
    for m in rows:
        shown = not m.unsent
        quote = quoted.get(m.reply_to_id) if shown else None
        result.append(
            schemas.MessageOut(
                id=m.id, sender=views.mini(m.sender, "self" if m.sender_id == viewer.id else "none"),
                mine=m.sender_id == viewer.id, unsent=m.unsent, created_at=m.created_at,
                content=m.content if shown else "", attachment=m.attachment if shown else "",
                media=views.media(m.media) if shown and m.media else None,
                post=shared.get(m.post_id) if shown else None, story=stories.get(m.story_id) if shown else None,
                reply_to=schemas.ReplyPreview(id=quote.id, username=quote.sender.username, text=preview_text(quote)) if quote else None,
                reactions=reactions.get(m.id, []),
            )
        )
    return result


@router.get("/conversations/{conversation_id}/messages", response_model=schemas.Page[schemas.MessageOut])
def messages(conversation_id: int, db: Db, viewer: Viewer, cursor: Cursor = None):
    row = joined(db, viewer, conversation_id)
    query = select(Message).options(joinedload(Message.sender), joinedload(Message.media)).where(Message.conversation_id == row.id)
    rows, following = newest(db, query, Message.id, cursor, 30)
    return {"items": message_out(db, viewer, rows), "next": following}


@router.post("/conversations/{conversation_id}/messages", status_code=201, response_model=schemas.MessageOut)
def send(conversation_id: int, body: schemas.MessageCreate, db: Db, viewer: Viewer):
    row = joined(db, viewer, conversation_id)
    others = [i for i in member_ids(db, row.id) if i != viewer.id]
    if not others:
        raise HTTPException(403, "There's nobody else in this chat.")
    if row.direct_key and is_blocked(db, viewer.id, others[0]):
        raise HTTPException(403, "You can't message this account.")
    attachment = ""
    if body.media_id:
        attachment = claim(db, viewer.id, [body.media_id])[0].kind
    if body.post_id:
        get_post(db, viewer, body.post_id)
        attachment = "post"
    if body.story_id:
        get_story(db, viewer, body.story_id)
        attachment = "story"
    if not body.content and not attachment:
        raise HTTPException(400, "Write a message first.")
    if body.reply_to_id and db.scalar(select(Message.conversation_id).where(Message.id == body.reply_to_id)) != row.id:
        raise HTTPException(400, "That message isn't in this chat.")
    message = Message(conversation_id=row.id, sender_id=viewer.id, attachment=attachment, **body.model_dump())
    db.add(message)
    db.flush()
    db.execute(
        update(Member).where(Member.conversation_id == row.id, Member.user_id == viewer.id).values(last_read_id=message.id)
    )
    db.commit()
    announce(db, row.id)
    return message_out(db, viewer, [message])[0]


@router.post("/conversations/{conversation_id}/read", status_code=204)
def mark_read(conversation_id: int, db: Db, viewer: Viewer):
    row = joined(db, viewer, conversation_id)
    latest = db.scalar(select(func.max(Message.id)).where(Message.conversation_id == row.id)) or 0
    changed = db.execute(
        update(Member)
        .where(Member.conversation_id == row.id, Member.user_id == viewer.id, Member.last_read_id < latest)
        .values(last_read_id=latest)
    ).rowcount
    db.commit()
    if changed:
        announce(db, row.id, "read")


def reachable(db: Session, viewer: User, message_id: int) -> Message:
    message = db.get(Message, message_id)
    if message is None or message.unsent:
        raise HTTPException(404, "That message is no longer there.")
    joined(db, viewer, message.conversation_id)
    return message


@router.put("/messages/{message_id}/reaction", status_code=204)
def react(message_id: int, body: schemas.ReactionIn, db: Db, viewer: Viewer):
    message = reachable(db, viewer, message_id)
    db.execute(
        insert(Reaction).values(message_id=message.id, user_id=viewer.id, emoji=body.emoji)
        .on_conflict_do_update(index_elements=["message_id", "user_id"], set_={"emoji": body.emoji})
    )
    db.commit()
    announce(db, message.conversation_id)


@router.delete("/messages/{message_id}/reaction", status_code=204)
def unreact(message_id: int, db: Db, viewer: Viewer):
    message = reachable(db, viewer, message_id)
    db.execute(delete(Reaction).where(Reaction.message_id == message.id, Reaction.user_id == viewer.id))
    db.commit()
    announce(db, message.conversation_id)


@router.delete("/messages/{message_id}", status_code=204)
def unsend(message_id: int, db: Db, viewer: Viewer):
    message = reachable(db, viewer, message_id)
    if message.sender_id != viewer.id:
        raise HTTPException(403, "You can only unsend your own messages.")
    files = (message.media.path, message.media.thumb_path) if message.media else ()
    media_id = message.media_id
    message.unsent, message.content = True, ""
    message.media_id = message.post_id = message.story_id = None
    db.flush()
    if media_id:
        db.execute(delete(Media).where(Media.id == media_id))
    db.execute(delete(Reaction).where(Reaction.message_id == message.id))
    db.commit()
    storage.remove(*files)
    announce(db, message.conversation_id)
