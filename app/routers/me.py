from fastapi import APIRouter, HTTPException, UploadFile
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError

from .. import schemas, storage
from ..models import Block, Conversation, Follow, Media, Member, Message, Notification, User
from ..notify import forget, notify, ping
from ..oauth2 import verify_password
from ..paging import Cursor, Db, Viewer, offset
from ..views import minis

router = APIRouter(tags=["Your account"])


def me_out(user: User) -> schemas.Me:
    return schemas.Me(
        username=user.username, name=user.name, avatar=storage.url(user.avatar_path), follow="self",
        email=user.email, bio=user.bio, website=user.website, is_private=user.is_private,
    )


@router.get("/me", response_model=schemas.Me)
def me(viewer: Viewer):
    return me_out(viewer)


@router.patch("/me", response_model=schemas.Me)
def update_me(body: schemas.ProfileUpdate, db: Db, viewer: Viewer):
    changes = body.model_dump(exclude_none=True)
    opening_up = viewer.is_private and changes.get("is_private") is False
    waiting: list[User] = []
    if opening_up:
        waiting = list(db.scalars(
            select(User).join(Follow, Follow.follower_id == User.id)
            .where(Follow.followee_id == viewer.id, Follow.accepted.is_(False))
        ))
        for user in waiting:
            accept(db, viewer, user)
    for field, value in changes.items():
        setattr(viewer, field, value)
    try:
        db.commit()
    except IntegrityError:
        raise HTTPException(409, "That username is taken.") from None
    ping(viewer.id, *[u.id for u in waiting])
    return me_out(viewer)


@router.post("/me/avatar", response_model=schemas.Me)
def set_avatar(file: UploadFile, db: Db, viewer: Viewer):
    old, viewer.avatar_path = viewer.avatar_path, storage.save_avatar(file.file)
    db.commit()
    storage.remove(old)
    return me_out(viewer)


@router.delete("/me/avatar", response_model=schemas.Me)
def remove_avatar(db: Db, viewer: Viewer):
    old, viewer.avatar_path = viewer.avatar_path, None
    db.commit()
    storage.remove(old)
    return me_out(viewer)


@router.post("/me/delete", status_code=204)
def delete_me(body: schemas.PasswordConfirm, db: Db, viewer: Viewer):
    """Permanently removes the account and everything it posted."""
    if not verify_password(body.password, viewer.password):
        raise HTTPException(403, "That password isn't right.")
    files = [viewer.avatar_path]
    for path, thumb in db.execute(select(Media.path, Media.thumb_path).where(Media.owner_id == viewer.id)):
        files += [path, thumb]
    db.execute(delete(User).where(User.id == viewer.id))
    # Chats nobody is left in.
    db.execute(delete(Conversation).where(Conversation.id.not_in(select(Member.conversation_id))))
    db.commit()
    storage.remove(*files)


@router.get("/me/blocked", response_model=schemas.Page[schemas.UserMini])
def blocked(db: Db, viewer: Viewer, cursor: Cursor = None):
    query = select(User).join(Block, Block.blocked_id == User.id).where(Block.blocker_id == viewer.id)
    rows, following = offset(db, query.order_by(Block.created_at.desc(), User.id), cursor)
    return {"items": minis(db, viewer, rows), "next": following}


@router.get("/counts", response_model=schemas.Counts)
def counts(db: Db, viewer: Viewer):
    return {
        "activity": db.scalar(
            select(func.count()).select_from(Notification)
            .where(Notification.user_id == viewer.id, Notification.read.is_(False), Notification.kind != "follow_request")
        ),
        "messages": db.scalar(
            select(func.count(func.distinct(Message.conversation_id)))
            .join(Member, Member.conversation_id == Message.conversation_id)
            .where(Member.user_id == viewer.id, Message.id > Member.last_read_id,
                   Message.sender_id != viewer.id, Message.unsent.is_(False))
        ),
        "requests": db.scalar(
            select(func.count()).select_from(Follow).where(Follow.followee_id == viewer.id, Follow.accepted.is_(False))
        ),
    }


# Follow requests

def accept(db: Db, viewer: User, user: User) -> None:
    db.execute(
        update(Follow).where(Follow.follower_id == user.id, Follow.followee_id == viewer.id).values(accepted=True)
    )
    forget(db, viewer.id, user, "follow_request")
    notify(db, viewer.id, user, "follow")
    notify(db, user.id, viewer, "follow_accept")


def waiting_user(db: Db, viewer: User, username: str) -> User:
    user = db.scalar(
        select(User).join(Follow, Follow.follower_id == User.id)
        .where(User.username == username.lower(), Follow.followee_id == viewer.id, Follow.accepted.is_(False))
    )
    if user is None:
        raise HTTPException(404, "That follow request is no longer there.")
    return user


@router.get("/follow-requests", response_model=schemas.Page[schemas.UserMini])
def follow_requests(db: Db, viewer: Viewer, cursor: Cursor = None):
    query = (
        select(User).join(Follow, Follow.follower_id == User.id)
        .where(Follow.followee_id == viewer.id, Follow.accepted.is_(False))
        .order_by(Follow.created_at.desc(), User.id)
    )
    rows, following = offset(db, query, cursor)
    return {"items": minis(db, viewer, rows), "next": following}


@router.post("/follow-requests/{username}", status_code=204)
def accept_request(username: str, db: Db, viewer: Viewer):
    user = waiting_user(db, viewer, username)
    accept(db, viewer, user)
    db.commit()
    ping(user.id, viewer.id)


@router.delete("/follow-requests/{username}", status_code=204)
def decline_request(username: str, db: Db, viewer: Viewer):
    user = waiting_user(db, viewer, username)
    db.execute(delete(Follow).where(Follow.follower_id == user.id, Follow.followee_id == viewer.id))
    forget(db, viewer.id, user, "follow_request")
    db.commit()
    ping(viewer.id)
