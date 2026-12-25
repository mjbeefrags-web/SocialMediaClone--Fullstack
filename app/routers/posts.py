from fastapi import APIRouter, HTTPException
from sqlalchemy import delete, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from .. import schemas, storage, views
from ..access import blocked_ids, following_ids, get_post, visible_posts
from ..models import Like, Media, Post, PostTag, Save, Tag, User
from ..notify import forget, notify, notify_mentions, ping, tags_in
from ..paging import Cursor, Db, Viewer, newest, offset
from .media import claim

router = APIRouter(tags=["Posts"])


def set_tags(db: Session, post: Post) -> None:
    db.execute(delete(PostTag).where(PostTag.post_id == post.id))
    names = tags_in(post.content)
    if names:
        db.execute(insert(Tag).values([{"name": n} for n in sorted(names)]).on_conflict_do_nothing())
        tag_ids = db.scalars(select(Tag.id).where(Tag.name.in_(names))).all()
        db.execute(insert(PostTag).values([{"post_id": post.id, "tag_id": t} for t in tag_ids]))


def own_post(db: Session, viewer: User, post_id: int) -> Post:
    post = get_post(db, viewer, post_id)
    if post.owner_id != viewer.id:
        raise HTTPException(403, "Only the person who posted this can change it.")
    return post


@router.get("/feed", response_model=schemas.Page[schemas.PostOut])
def feed(db: Db, viewer: Viewer, cursor: Cursor = None):
    query = visible_posts(viewer.id).where(
        Post.published, or_(Post.owner_id == viewer.id, Post.owner_id.in_(following_ids(viewer.id)))
    )
    rows, following = newest(db, query, Post.id, cursor, 8)
    return {"items": views.posts(db, viewer, rows), "next": following}


@router.post("/posts", status_code=201, response_model=schemas.PostOut)
def create_post(body: schemas.PostCreate, db: Db, viewer: Viewer):
    if not body.media_ids and not body.content:
        raise HTTPException(400, "Add a photo, a video or some words first.")
    media = claim(db, viewer.id, body.media_ids)
    if body.kind == "flicker" and [m.kind for m in media] != ["video"]:
        raise HTTPException(400, "A Flicker needs exactly one video.")
    post = Post(owner_id=viewer.id, **body.model_dump(exclude={"media_ids", "alts"}))
    db.add(post)
    db.flush()
    for position, item in enumerate(media):
        item.post_id, item.position = post.id, position
        item.alt = body.alts[position] if position < len(body.alts) else ""
    set_tags(db, post)
    told = notify_mentions(db, viewer, post, post.content)
    db.commit()
    ping(*told)
    return views.posts(db, viewer, [post])[0]


@router.get("/posts/{post_id}", response_model=schemas.PostOut)
def read_post(post_id: int, db: Db, viewer: Viewer):
    return views.posts(db, viewer, [get_post(db, viewer, post_id)])[0]


@router.patch("/posts/{post_id}", response_model=schemas.PostOut)
def update_post(post_id: int, body: schemas.PostUpdate, db: Db, viewer: Viewer):
    post = own_post(db, viewer, post_id)
    changes = body.model_dump(exclude_none=True)
    if changes.get("content") == "" and not post.media:
        raise HTTPException(400, "A post without a photo needs some words.")
    if "content" in changes and changes["content"] != post.content:
        post.edited_at = views.now()
    for field, value in changes.items():
        setattr(post, field, value)
    if "content" in changes:
        set_tags(db, post)
    db.commit()
    return views.posts(db, viewer, [post])[0]


@router.delete("/posts/{post_id}", status_code=204)
def delete_post(post_id: int, db: Db, viewer: Viewer):
    post = own_post(db, viewer, post_id)
    files = [path for m in post.media for path in (m.path, m.thumb_path)]
    db.execute(delete(Media).where(Media.post_id == post.id))
    db.execute(delete(Post).where(Post.id == post.id))
    db.commit()
    storage.remove(*files)


@router.post("/posts/{post_id}/like", status_code=204)
def like(post_id: int, db: Db, viewer: Viewer):
    post = get_post(db, viewer, post_id)
    added = db.execute(insert(Like).values(user_id=viewer.id, post_id=post.id).on_conflict_do_nothing()).rowcount
    if added:
        notify(db, post.owner_id, viewer, "like", post_id=post.id)
    db.commit()
    if added and post.owner_id != viewer.id:
        ping(post.owner_id)


@router.delete("/posts/{post_id}/like", status_code=204)
def unlike(post_id: int, db: Db, viewer: Viewer):
    post = get_post(db, viewer, post_id)
    db.execute(delete(Like).where(Like.user_id == viewer.id, Like.post_id == post.id))
    forget(db, post.owner_id, viewer, "like", post_id=post.id)
    db.commit()


@router.get("/posts/{post_id}/likes", response_model=schemas.Page[schemas.UserMini])
def liked_by(post_id: int, db: Db, viewer: Viewer, cursor: Cursor = None):
    post = get_post(db, viewer, post_id)
    if post.likes_hidden and post.owner_id != viewer.id:
        raise HTTPException(403, "Likes are hidden on this post.")
    query = (
        select(User).join(Like, Like.user_id == User.id)
        .where(Like.post_id == post.id, User.id.not_in(blocked_ids(viewer.id)))
        .order_by(Like.created_at.desc(), User.id)
    )
    rows, following = offset(db, query, cursor, 30)
    return {"items": views.minis(db, viewer, rows), "next": following}


@router.post("/posts/{post_id}/save", status_code=204)
def save(post_id: int, db: Db, viewer: Viewer):
    post = get_post(db, viewer, post_id)
    db.execute(insert(Save).values(user_id=viewer.id, post_id=post.id).on_conflict_do_nothing())
    db.commit()


@router.delete("/posts/{post_id}/save", status_code=204)
def unsave(post_id: int, db: Db, viewer: Viewer):
    db.execute(delete(Save).where(Save.user_id == viewer.id, Save.post_id == post_id))
    db.commit()


def _collection(model, db: Session, viewer: User, cursor: int | None):
    query = (
        visible_posts(viewer.id).join(model, model.post_id == Post.id)
        .where(model.user_id == viewer.id, Post.published).order_by(model.created_at.desc(), Post.id.desc())
    )
    rows, following = offset(db, query, cursor)
    return {"items": views.posts(db, viewer, rows), "next": following}


@router.get("/saved", response_model=schemas.Page[schemas.PostOut])
def saved(db: Db, viewer: Viewer, cursor: Cursor = None):
    return _collection(Save, db, viewer, cursor)


@router.get("/liked", response_model=schemas.Page[schemas.PostOut])
def liked(db: Db, viewer: Viewer, cursor: Cursor = None):
    return _collection(Like, db, viewer, cursor)


@router.get("/archive", response_model=schemas.Page[schemas.PostOut])
def archive(db: Db, viewer: Viewer, cursor: Cursor = None):
    query = visible_posts(viewer.id).where(Post.owner_id == viewer.id, Post.published.is_(False))
    rows, following = newest(db, query, Post.id, cursor)
    return {"items": views.posts(db, viewer, rows), "next": following}
