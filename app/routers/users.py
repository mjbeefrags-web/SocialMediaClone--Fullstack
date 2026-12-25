from typing import Literal

from fastapi import APIRouter, HTTPException
from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert

from .. import schemas
from ..access import blocked_ids, following_ids, get_user, is_blocked, may_view, visible_posts
from ..models import Block, Follow, Post, Story, User
from ..notify import forget, notify, ping
from ..paging import Cursor, Db, Viewer, newest, offset
from ..views import follow_states, mini, minis, now, posts

router = APIRouter(tags=["People"])


@router.get("/suggestions", response_model=list[schemas.UserMini])
def suggestions(db: Db, viewer: Viewer):
    """People your follows follow, then the most followed accounts."""
    followers = select(func.count()).select_from(Follow).where(Follow.followee_id == User.id, Follow.accepted)
    mutual = followers.where(Follow.follower_id.in_(following_ids(viewer.id))).scalar_subquery()
    asked = select(Follow.followee_id).where(Follow.follower_id == viewer.id)
    rows = db.scalars(
        select(User)
        .where(User.id != viewer.id, User.id.not_in(asked), User.id.not_in(blocked_ids(viewer.id)))
        .order_by(mutual.desc(), followers.scalar_subquery().desc(), User.id).limit(12)
    ).all()
    return minis(db, viewer, rows)


@router.get("/users/{username}", response_model=schemas.Profile)
def profile(username: str, db: Db, viewer: Viewer):
    user = get_user(db, viewer, username)
    hidden = blocked_ids(viewer.id)
    open_to_viewer = may_view(db, viewer, user)
    shared = db.scalars(
        select(User.username).join(Follow, Follow.follower_id == User.id)
        .where(Follow.followee_id == user.id, Follow.accepted, User.id.in_(following_ids(viewer.id)), User.id.not_in(hidden))
        .order_by(User.id).limit(3)
    ).all() if user.id != viewer.id else []

    def count(model, *where) -> int:
        return db.scalar(select(func.count()).select_from(model).where(*where))

    return schemas.Profile(
        **mini(user, follow_states(db, viewer, [user.id]).get(user.id, "none")).model_dump(),
        bio=user.bio, website=user.website, is_private=user.is_private,
        posts=count(Post, Post.owner_id == user.id, Post.published),
        followers=count(Follow, Follow.followee_id == user.id, Follow.accepted, Follow.follower_id.not_in(hidden)),
        following=count(Follow, Follow.follower_id == user.id, Follow.accepted, Follow.followee_id.not_in(hidden)),
        follows_you=count(Follow, Follow.follower_id == user.id, Follow.followee_id == viewer.id, Follow.accepted) > 0,
        blocked=db.get(Block, (viewer.id, user.id)) is not None,
        can_view=open_to_viewer,
        has_story=open_to_viewer and count(Story, Story.user_id == user.id, Story.expires_at > now()) > 0,
        shared=list(shared),
    )


@router.get("/users/{username}/posts", response_model=schemas.Page[schemas.PostOut])
def user_posts(username: str, db: Db, viewer: Viewer, kind: Literal["post", "flicker"] | None = None, cursor: Cursor = None):
    user = get_user(db, viewer, username)
    query = visible_posts(viewer.id).where(Post.owner_id == user.id, Post.published)
    if kind:
        query = query.where(Post.kind == kind)
    rows, following = newest(db, query, Post.id, cursor)
    return {"items": posts(db, viewer, rows), "next": following}


@router.get("/users/{username}/people/{side}", response_model=schemas.Page[schemas.UserMini])
def follow_list(username: str, side: Literal["followers", "following"], db: Db, viewer: Viewer, cursor: Cursor = None):
    user = get_user(db, viewer, username)
    if not may_view(db, viewer, user):
        raise HTTPException(403, "Follow this account to see this list.")
    mine, theirs = Follow.followee_id, Follow.follower_id
    if side == "following":
        mine, theirs = theirs, mine
    query = (
        select(User).join(Follow, theirs == User.id)
        .where(mine == user.id, Follow.accepted, User.id.not_in(blocked_ids(viewer.id)))
        .order_by(Follow.created_at.desc(), User.id)
    )
    rows, following = offset(db, query, cursor, 30)
    return {"items": minis(db, viewer, rows), "next": following}


@router.post("/users/{username}/follow", response_model=schemas.UserMini)
def follow(username: str, db: Db, viewer: Viewer):
    user = get_user(db, viewer, username)
    if user.id == viewer.id:
        raise HTTPException(400, "You can't follow yourself.")
    if is_blocked(db, viewer.id, user.id):
        raise HTTPException(403, "Unblock this account to follow it.")
    added = db.execute(
        insert(Follow).values(follower_id=viewer.id, followee_id=user.id, accepted=not user.is_private).on_conflict_do_nothing()
    ).rowcount
    if added:
        notify(db, user.id, viewer, "follow_request" if user.is_private else "follow")
    db.commit()
    if added:
        ping(user.id)
    return minis(db, viewer, [user])[0]


@router.delete("/users/{username}/follow", response_model=schemas.UserMini)
def unfollow(username: str, db: Db, viewer: Viewer):
    user = get_user(db, viewer, username)
    db.execute(delete(Follow).where(Follow.follower_id == viewer.id, Follow.followee_id == user.id))
    for kind in ("follow", "follow_request"):
        forget(db, user.id, viewer, kind)
    db.commit()
    ping(user.id)
    return mini(user)


@router.delete("/users/{username}/follower", status_code=204)
def remove_follower(username: str, db: Db, viewer: Viewer):
    user = get_user(db, viewer, username)
    db.execute(delete(Follow).where(Follow.follower_id == user.id, Follow.followee_id == viewer.id))
    db.commit()


@router.post("/users/{username}/block", status_code=204)
def block(username: str, db: Db, viewer: Viewer):
    user = get_user(db, viewer, username)
    if user.id == viewer.id:
        raise HTTPException(400, "You can't block yourself.")
    db.execute(insert(Block).values(blocker_id=viewer.id, blocked_id=user.id).on_conflict_do_nothing())
    db.execute(
        delete(Follow).where(
            or_(
                and_(Follow.follower_id == viewer.id, Follow.followee_id == user.id),
                and_(Follow.follower_id == user.id, Follow.followee_id == viewer.id),
            )
        )
    )
    db.commit()


@router.delete("/users/{username}/block", status_code=204)
def unblock(username: str, db: Db, viewer: Viewer):
    user = db.scalar(select(User).where(User.username == username.lower()))
    if user:
        db.execute(delete(Block).where(Block.blocker_id == viewer.id, Block.blocked_id == user.id))
        db.commit()
