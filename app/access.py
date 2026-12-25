"""Who can see what. Every list, count and lookup goes through these rules."""
from fastapi import HTTPException
from sqlalchemy import ColumnElement, Select, and_, func, or_, select, union_all
from sqlalchemy.orm import Session, contains_eager, selectinload

from .models import Block, Follow, Post, Story, User


def blocked_ids(viewer_id: int):
    """Accounts the viewer blocked, plus accounts that blocked the viewer."""
    both = union_all(
        select(Block.blocked_id.label("id")).where(Block.blocker_id == viewer_id),
        select(Block.blocker_id.label("id")).where(Block.blocked_id == viewer_id),
    ).subquery()
    return select(both.c.id)


def following_ids(viewer_id: int):
    return select(Follow.followee_id).where(Follow.follower_id == viewer_id, Follow.accepted)


def can_view(viewer_id: int) -> ColumnElement[bool]:
    """SQL condition on User: the viewer may see this account's content."""
    return or_(
        User.id == viewer_id,
        and_(
            User.id.not_in(blocked_ids(viewer_id)),
            or_(User.is_private.is_(False), User.id.in_(following_ids(viewer_id))),
        ),
    )


def visible_posts(viewer_id: int) -> Select[tuple[Post]]:
    """Posts the viewer may open. Archived posts are included only for their owner."""
    return (
        select(Post)
        .join(User, Post.owner_id == User.id)
        .where(can_view(viewer_id), or_(Post.published, Post.owner_id == viewer_id))
        .options(contains_eager(Post.owner), selectinload(Post.media))
    )


def visible_stories(viewer_id: int) -> Select[tuple[Story]]:
    """Stories from accounts the viewer may see, whether or not they have expired."""
    return (
        select(Story)
        .join(User, Story.user_id == User.id)
        .where(can_view(viewer_id))
        .options(contains_eager(Story.user), selectinload(Story.media))
    )


def get_post(db: Session, viewer: User, post_id: int) -> Post:
    post = db.scalar(visible_posts(viewer.id).where(Post.id == post_id))
    if post is None:
        raise HTTPException(404, "This post isn't available.")
    return post


def get_user(db: Session, viewer: User, username: str) -> User:
    """An account by name. Accounts that blocked the viewer look like they don't exist."""
    user = db.scalar(select(User).where(User.username == username.lower()))
    if user is None or db.get(Block, (user.id, viewer.id)):
        raise HTTPException(404, "This account isn't available.")
    return user


def is_blocked(db: Session, a: int, b: int) -> bool:
    return bool(
        db.scalar(
            select(func.count()).select_from(Block).where(
                or_(and_(Block.blocker_id == a, Block.blocked_id == b), and_(Block.blocker_id == b, Block.blocked_id == a))
            )
        )
    )


def may_view(db: Session, viewer: User, user: User) -> bool:
    return db.scalar(select(User.id).where(User.id == user.id, can_view(viewer.id))) is not None
