import re

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .access import can_view, is_blocked
from .models import Notification, Post, User
from .realtime import hub

TAG = re.compile(r"(?<![\w#&])#(\w{1,60})")
MENTION = re.compile(r"(?<![\w@.])@([A-Za-z0-9_][A-Za-z0-9_.]{1,28}[A-Za-z0-9_])")


def tags_in(text: str) -> set[str]:
    return {t.lower() for t in TAG.findall(text) if not t.isdigit()}


def mentions_in(text: str) -> set[str]:
    return {m.lower() for m in MENTION.findall(text)}


def notify(db: Session, user_id: int, actor: User, kind: str, **refs: int | None) -> None:
    """Records one notification. Repeating the same action replaces the earlier one."""
    if user_id == actor.id or is_blocked(db, user_id, actor.id):
        return
    forget(db, user_id, actor, kind, **refs)
    db.add(Notification(user_id=user_id, actor_id=actor.id, kind=kind, **refs))


def forget(db: Session, user_id: int, actor: User, kind: str, **refs: int | None) -> None:
    db.execute(
        delete(Notification).where(
            Notification.user_id == user_id, Notification.actor_id == actor.id, Notification.kind == kind,
            *[getattr(Notification, name) == value for name, value in refs.items()],
        )
    )


def notify_mentions(db: Session, actor: User, post: Post, text: str, skip: set[int] = frozenset(), comment_id: int | None = None) -> set[int]:
    """Tells mentioned people, but only those who are able to open the post."""
    names = mentions_in(text)
    if not names or not post.published:
        return set()
    told = set()
    for user in db.scalars(select(User).where(User.username.in_(names))):
        allowed = db.scalar(select(User.id).where(User.id == post.owner_id, can_view(user.id)))
        if allowed and user.id not in skip and user.id != actor.id:
            notify(db, user.id, actor, "mention", post_id=post.id, comment_id=comment_id)
            told.add(user.id)
    return told


def ping(*user_ids: int) -> None:
    hub.push(user_ids, {"type": "activity"})
