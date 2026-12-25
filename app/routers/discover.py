from fastapi import APIRouter
from sqlalchemy import func, select

from .. import schemas, views
from ..access import blocked_ids, following_ids, visible_posts
from ..models import Comment, Follow, Like, Post, PostTag, Tag, User
from ..paging import Cursor, Db, Viewer, newest, offset

router = APIRouter(tags=["Discover"])


def popularity():
    likes = select(func.count()).select_from(Like).where(Like.post_id == Post.id).scalar_subquery()
    comments = select(func.count()).select_from(Comment).where(Comment.post_id == Post.id).scalar_subquery()
    return likes + comments * 2


@router.get("/explore", response_model=schemas.Page[schemas.PostOut])
def explore(db: Db, viewer: Viewer, cursor: Cursor = None):
    """Popular posts with a photo or video from accounts you don't follow yet."""
    query = (
        visible_posts(viewer.id)
        .where(Post.published, Post.owner_id != viewer.id, Post.owner_id.not_in(following_ids(viewer.id)), Post.media.any())
        .order_by(popularity().desc(), Post.id.desc())
    )
    rows, following = offset(db, query, cursor, 24)
    return {"items": views.posts(db, viewer, rows), "next": following}


@router.get("/flickers", response_model=schemas.Page[schemas.PostOut])
def flickers(db: Db, viewer: Viewer, cursor: Cursor = None):
    query = visible_posts(viewer.id).where(Post.published, Post.kind == "flicker")
    rows, following = newest(db, query, Post.id, cursor, 6)
    return {"items": views.posts(db, viewer, rows), "next": following}


def tag_counts(viewer: User):
    """Counts only posts the viewer could open, so tags never hint at private ones."""
    seen = visible_posts(viewer.id).where(Post.published).with_only_columns(Post.id).subquery()
    total = func.count().label("total")
    query = (
        select(Tag.name, total).select_from(Tag)
        .join(PostTag, PostTag.tag_id == Tag.id).join(seen, seen.c.id == PostTag.post_id).group_by(Tag.id)
    )
    return query, total


@router.get("/search", response_model=schemas.SearchResults)
def search(db: Db, viewer: Viewer, q: str = ""):
    text = q.strip()[:60]
    term = text.lstrip("@#")
    if not term:
        return {"people": [], "tags": []}
    people = []
    if not text.startswith("#"):
        followers = select(func.count()).select_from(Follow).where(Follow.followee_id == User.id, Follow.accepted).scalar_subquery()
        people = db.scalars(
            select(User)
            .where(User.username.icontains(term, autoescape=True) | User.name.icontains(term, autoescape=True),
                   User.id.not_in(blocked_ids(viewer.id)))
            .order_by((User.username == term.lower()).desc(), User.username.istartswith(term, autoescape=True).desc(),
                      followers.desc(), User.id)
            .limit(12)
        ).all()
    tags = []
    if not text.startswith("@"):
        query, total = tag_counts(viewer)
        found = db.execute(query.where(Tag.name.istartswith(term, autoescape=True)).order_by(total.desc(), Tag.name).limit(8))
        tags = [{"name": name, "posts": count} for name, count in found]
    return {"people": views.minis(db, viewer, people), "tags": tags}


@router.get("/trending", response_model=list[schemas.TagOut])
def trending(db: Db, viewer: Viewer):
    query, total = tag_counts(viewer)
    return [{"name": name, "posts": count} for name, count in db.execute(query.order_by(total.desc(), Tag.name).limit(8))]


@router.get("/tags/{name}", response_model=schemas.TagPage)
def tag(name: str, db: Db, viewer: Viewer, cursor: Cursor = None):
    tagged = select(PostTag.post_id).join(Tag, Tag.id == PostTag.tag_id).where(Tag.name == name.lower())
    query = visible_posts(viewer.id).where(Post.published, Post.id.in_(tagged))
    rows, following = newest(db, query, Post.id, cursor)
    total = db.scalar(select(func.count()).select_from(query.with_only_columns(Post.id).subquery()))
    return {"items": views.posts(db, viewer, rows), "next": following, "total": total}
