from fastapi import APIRouter, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import joinedload

from .. import schemas, views
from ..access import blocked_ids, get_post, is_blocked
from ..models import Comment, CommentLike, User
from ..notify import forget, notify, notify_mentions, ping
from ..paging import Cursor, Db, Viewer, newest

router = APIRouter(tags=["Comments"])


def get_comment(db: Db, viewer: User, comment_id: int) -> Comment:
    comment = db.get(Comment, comment_id)
    if comment is None or is_blocked(db, viewer.id, comment.user_id):
        raise HTTPException(404, "This comment is no longer there.")
    return comment


@router.get("/posts/{post_id}/comments", response_model=schemas.Page[schemas.CommentOut])
def list_comments(post_id: int, db: Db, viewer: Viewer, cursor: Cursor = None):
    post = get_post(db, viewer, post_id)
    query = (
        select(Comment).options(joinedload(Comment.user))
        .where(Comment.post_id == post.id, Comment.parent_id.is_(None), Comment.user_id.not_in(blocked_ids(viewer.id)))
    )
    rows, following = newest(db, query, Comment.id, cursor, 20)
    return {"items": views.comments(db, viewer, post, rows), "next": following}


@router.post("/posts/{post_id}/comments", status_code=201, response_model=schemas.CommentOut)
def add_comment(post_id: int, body: schemas.CommentCreate, db: Db, viewer: Viewer):
    post = get_post(db, viewer, post_id)
    if post.comments_off:
        raise HTTPException(403, "Comments are turned off for this post.")
    told: set[int] = set()
    parent_id = None
    if body.parent_id:
        target = get_comment(db, viewer, body.parent_id)
        if target.post_id != post.id:
            raise HTTPException(400, "That comment belongs to another post.")
        # Replies to a reply join the same thread.
        parent_id = target.parent_id or target.id
        told.add(target.user_id)
    comment = Comment(post_id=post.id, user_id=viewer.id, parent_id=parent_id, content=body.content)
    db.add(comment)
    db.flush()
    for user_id in told:
        notify(db, user_id, viewer, "reply", post_id=post.id, comment_id=comment.id)
    if post.owner_id not in told:
        notify(db, post.owner_id, viewer, "comment", post_id=post.id, comment_id=comment.id)
        told.add(post.owner_id)
    told |= notify_mentions(db, viewer, post, comment.content, told, comment.id)
    db.commit()
    ping(*told - {viewer.id})
    return views.comments(db, viewer, post, [comment])[0]


@router.delete("/comments/{comment_id}", status_code=204)
def delete_comment(comment_id: int, db: Db, viewer: Viewer):
    comment = get_comment(db, viewer, comment_id)
    post = get_post(db, viewer, comment.post_id)
    if viewer.id not in (comment.user_id, post.owner_id):
        raise HTTPException(403, "You can only delete your own comments, or comments on your posts.")
    db.execute(delete(Comment).where(Comment.id == comment.id))
    db.commit()


@router.post("/comments/{comment_id}/like", status_code=204)
def like_comment(comment_id: int, db: Db, viewer: Viewer):
    comment = get_comment(db, viewer, comment_id)
    get_post(db, viewer, comment.post_id)
    added = db.execute(insert(CommentLike).values(user_id=viewer.id, comment_id=comment.id).on_conflict_do_nothing()).rowcount
    if added:
        notify(db, comment.user_id, viewer, "comment_like", post_id=comment.post_id, comment_id=comment.id)
    db.commit()
    if added and comment.user_id != viewer.id:
        ping(comment.user_id)


@router.delete("/comments/{comment_id}/like", status_code=204)
def unlike_comment(comment_id: int, db: Db, viewer: Viewer):
    comment = get_comment(db, viewer, comment_id)
    db.execute(delete(CommentLike).where(CommentLike.user_id == viewer.id, CommentLike.comment_id == comment.id))
    forget(db, comment.user_id, viewer, "comment_like", post_id=comment.post_id, comment_id=comment.id)
    db.commit()
