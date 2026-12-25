from fastapi import APIRouter, HTTPException
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import joinedload

from .. import schemas, storage, views
from ..access import blocked_ids, get_post, get_user, visible_posts
from ..models import Comment, Media, Notification, Post, Report, Story
from ..paging import Cursor, Db, Viewer, newest
from .comments import get_comment
from .messages import reachable
from .stories import get_story

router = APIRouter(tags=["Activity"])


@router.get("/notifications", response_model=schemas.Page[schemas.NotificationOut])
def notifications(db: Db, viewer: Viewer, cursor: Cursor = None):
    query = (
        select(Notification).options(joinedload(Notification.actor))
        .where(Notification.user_id == viewer.id, Notification.kind != "follow_request",
               Notification.actor_id.not_in(blocked_ids(viewer.id)))
    )
    rows, following = newest(db, query, Notification.id, cursor, 30)
    post_ids = [n.post_id for n in rows if n.post_id]
    posts = {p.id: p for p in db.scalars(visible_posts(viewer.id).where(Post.id.in_(post_ids))).unique()}
    stories = dict(
        db.execute(
            select(Story.id, Media.thumb_path).join(Media, Media.id == Story.media_id)
            .where(Story.id.in_([n.story_id for n in rows if n.story_id]))
        ).all()
    )
    comment_ids = [n.comment_id for n in rows if n.comment_id]
    texts = dict(db.execute(select(Comment.id, Comment.content).where(Comment.id.in_(comment_ids))).all())
    people = views.minis(db, viewer, [n.actor for n in rows])
    items = []
    for n, actor in zip(rows, people):
        post = posts.get(n.post_id)
        if n.post_id and post is None:
            continue  # the post was archived or made private since
        thumb = stories.get(n.story_id) if n.story_id else (post.media[0].thumb_path if post and post.media else None)
        items.append(
            schemas.NotificationOut(
                id=n.id, kind=n.kind, actor=actor, post_id=n.post_id, thumb=storage.url(thumb),
                text=texts.get(n.comment_id, ""), read=n.read, created_at=n.created_at,
            )
        )
    return {"items": items, "next": following}


@router.post("/notifications/read", status_code=204)
def mark_read(db: Db, viewer: Viewer):
    db.execute(update(Notification).where(Notification.user_id == viewer.id, Notification.read.is_(False)).values(read=True))
    db.commit()


@router.post("/reports", status_code=204)
def report(body: schemas.ReportIn, db: Db, viewer: Viewer):
    """Saves a report in the `reports` table. You can only report what you can see."""
    if body.target_type == "user":
        target_id = get_user(db, viewer, body.username or "").id
    elif body.target_id is None:
        raise HTTPException(400, "Nothing was selected to report.")
    else:
        target_id = body.target_id
        if body.target_type == "comment":
            get_post(db, viewer, get_comment(db, viewer, target_id).post_id)
        else:
            {"post": get_post, "story": get_story, "message": reachable}[body.target_type](db, viewer, target_id)
    db.execute(
        insert(Report).values(reporter_id=viewer.id, target_type=body.target_type, target_id=target_id, reason=body.reason)
        .on_conflict_do_nothing()
    )
    db.commit()
