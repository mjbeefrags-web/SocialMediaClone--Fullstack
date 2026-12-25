"""Turns database rows into API responses, loading counts and flags in batches."""
from collections import defaultdict
from collections.abc import Iterable, Sequence
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import schemas
from .access import blocked_ids
from .models import Comment, CommentLike, Follow, Like, Media, Post, Save, Story, StoryView, User
from .storage import url


def now() -> datetime:
    return datetime.now(timezone.utc)


def follow_states(db: Session, viewer: User, user_ids: Iterable[int]) -> dict[int, str]:
    rows = db.execute(
        select(Follow.followee_id, Follow.accepted).where(
            Follow.follower_id == viewer.id, Follow.followee_id.in_(set(user_ids))
        )
    )
    states = {uid: "following" if accepted else "requested" for uid, accepted in rows}
    states[viewer.id] = "self"
    return states


def mini(user: User, follow: str = "none") -> schemas.UserMini:
    return schemas.UserMini(username=user.username, name=user.name, avatar=url(user.avatar_path), follow=follow)


def minis(db: Session, viewer: User, users: Sequence[User]) -> list[schemas.UserMini]:
    states = follow_states(db, viewer, [u.id for u in users])
    return [mini(u, states.get(u.id, "none")) for u in users]


def media(item: Media) -> schemas.MediaOut:
    return schemas.MediaOut(
        id=item.id, kind=item.kind, url=url(item.path), thumb=url(item.thumb_path),
        width=item.width, height=item.height, alt=item.alt,
    )


def _counts(db: Session, column, ids, *where) -> dict[int, int]:
    return dict(db.execute(select(column, func.count()).where(column.in_(ids), *where).group_by(column)).all())


def posts(db: Session, viewer: User, rows: Sequence[Post]) -> list[schemas.PostOut]:
    ids = [p.id for p in rows]
    if not ids:
        return []
    hidden = blocked_ids(viewer.id)
    likes = _counts(db, Like.post_id, ids, Like.user_id.not_in(hidden))
    comments = _counts(db, Comment.post_id, ids, Comment.user_id.not_in(hidden))
    liked = set(db.scalars(select(Like.post_id).where(Like.user_id == viewer.id, Like.post_id.in_(ids))))
    saved = set(db.scalars(select(Save.post_id).where(Save.user_id == viewer.id, Save.post_id.in_(ids))))
    states = follow_states(db, viewer, [p.owner_id for p in rows])
    result = []
    for post in rows:
        mine = post.owner_id == viewer.id
        result.append(
            schemas.PostOut(
                id=post.id, kind=post.kind, title=post.title, content=post.content, location=post.location,
                published=post.published, comments_off=post.comments_off, likes_hidden=post.likes_hidden,
                created_at=post.created_at, edited=post.edited_at is not None,
                owner=mini(post.owner, states.get(post.owner_id, "none")),
                media=[media(m) for m in post.media],
                likes=None if post.likes_hidden and not mine else likes.get(post.id, 0),
                comments=comments.get(post.id, 0), liked=post.id in liked, saved=post.id in saved, mine=mine,
            )
        )
    return result


def comments(db: Session, viewer: User, post: Post, rows: Sequence[Comment]) -> list[schemas.CommentOut]:
    """Top-level comments with their replies, oldest reply first."""
    hidden = blocked_ids(viewer.id)
    replies = db.scalars(
        select(Comment)
        .where(Comment.parent_id.in_([c.id for c in rows]), Comment.user_id.not_in(hidden))
        .order_by(Comment.id)
    ).all()
    everything = [*rows, *replies]
    ids = [c.id for c in everything]
    likes = _counts(db, CommentLike.comment_id, ids, CommentLike.user_id.not_in(hidden))
    liked = set(
        db.scalars(select(CommentLike.comment_id).where(CommentLike.user_id == viewer.id, CommentLike.comment_id.in_(ids)))
    )
    states = follow_states(db, viewer, [c.user_id for c in everything])

    def one(c: Comment) -> schemas.CommentOut:
        return schemas.CommentOut(
            id=c.id, content=c.content, created_at=c.created_at, user=mini(c.user, states.get(c.user_id, "none")),
            likes=likes.get(c.id, 0), liked=c.id in liked, can_delete=viewer.id in (c.user_id, post.owner_id),
        )

    children: dict[int, list[schemas.CommentOut]] = defaultdict(list)
    for reply in replies:
        children[reply.parent_id].append(one(reply))
    result = [one(c) for c in rows]
    for item in result:
        item.replies = children[item.id]
    return result


def stories(db: Session, viewer: User, rows: Sequence[Story]) -> list[schemas.StoryOut]:
    ids = [s.id for s in rows]
    mine = {v.story_id: v for v in db.scalars(select(StoryView).where(StoryView.user_id == viewer.id, StoryView.story_id.in_(ids)))}
    views = _counts(db, StoryView.story_id, ids, StoryView.user_id.not_in(blocked_ids(viewer.id)))
    return [
        schemas.StoryOut(
            id=s.id, media=media(s.media), caption=s.caption, created_at=s.created_at,
            seen=s.user_id == viewer.id or s.id in mine,
            liked=s.id in mine and mine[s.id].liked,
            views=views.get(s.id, 0) if s.user_id == viewer.id else None,
        )
        for s in rows
    ]
