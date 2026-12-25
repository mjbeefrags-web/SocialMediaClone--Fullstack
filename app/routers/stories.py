from datetime import timedelta

from fastapi import APIRouter, HTTPException
from sqlalchemy import delete, or_, select
from sqlalchemy.dialects.postgresql import insert

from .. import schemas, storage, views
from ..access import blocked_ids, following_ids, get_user, may_view, visible_stories
from ..models import Highlight, HighlightStory, Media, Story, StoryView, User
from ..notify import forget, notify, ping
from ..paging import Cursor, Db, Viewer, newest
from .media import claim

router = APIRouter(tags=["Stories"])
LIFETIME = timedelta(hours=24)


def get_story(db: Db, viewer: User, story_id: int) -> Story:
    """A story that is still live, is in a highlight, or is the viewer's own."""
    kept = select(HighlightStory.story_id)
    story = db.scalar(
        visible_stories(viewer.id).where(
            Story.id == story_id, or_(Story.expires_at > views.now(), Story.user_id == viewer.id, Story.id.in_(kept))
        )
    )
    if story is None:
        raise HTTPException(404, "This story is no longer available.")
    return story


def own_story(db: Db, viewer: User, story_id: int) -> Story:
    story = get_story(db, viewer, story_id)
    if story.user_id != viewer.id:
        raise HTTPException(403, "Only the person who shared this story can do that.")
    return story


@router.post("/stories", status_code=201, response_model=schemas.StoryOut)
def add_story(body: schemas.StoryCreate, db: Db, viewer: Viewer):
    claim(db, viewer.id, [body.media_id])
    story = Story(user_id=viewer.id, media_id=body.media_id, caption=body.caption, expires_at=views.now() + LIFETIME)
    db.add(story)
    db.commit()
    return views.stories(db, viewer, [story])[0]


def grouped(db: Db, viewer: User, rows: list[Story]) -> list[schemas.StoryGroup]:
    groups: dict[int, tuple[User, list[schemas.StoryOut]]] = {}
    for row, out in zip(rows, views.stories(db, viewer, rows)):
        groups.setdefault(row.user_id, (row.user, []))[1].append(out)
    return [
        schemas.StoryGroup(
            user=views.mini(user, "self" if user.id == viewer.id else "none"), seen=all(s.seen for s in items), stories=items
        )
        for user, items in groups.values()
    ]


@router.get("/stories", response_model=list[schemas.StoryGroup])
def tray(db: Db, viewer: Viewer):
    """Live stories from people you follow: yours first, then unseen, then seen."""
    rows = db.scalars(
        visible_stories(viewer.id)
        .where(Story.expires_at > views.now(), or_(Story.user_id == viewer.id, Story.user_id.in_(following_ids(viewer.id))))
        .order_by(Story.id)
    ).all()
    return sorted(grouped(db, viewer, rows), key=lambda g: (g.user.username != viewer.username, g.seen, -g.stories[-1].id))


@router.get("/stories/archive", response_model=schemas.Page[schemas.StoryOut])
def story_archive(db: Db, viewer: Viewer, cursor: Cursor = None):
    rows, following = newest(db, visible_stories(viewer.id).where(Story.user_id == viewer.id), Story.id, cursor, 30)
    return {"items": views.stories(db, viewer, rows), "next": following}


@router.get("/users/{username}/stories", response_model=list[schemas.StoryGroup])
def user_stories(username: str, db: Db, viewer: Viewer):
    user = get_user(db, viewer, username)
    rows = db.scalars(
        visible_stories(viewer.id).where(Story.user_id == user.id, Story.expires_at > views.now()).order_by(Story.id)
    ).all()
    return grouped(db, viewer, rows)


@router.post("/stories/{story_id}/view", status_code=204)
def view(story_id: int, db: Db, viewer: Viewer):
    story = get_story(db, viewer, story_id)
    if story.user_id != viewer.id:
        db.execute(insert(StoryView).values(story_id=story.id, user_id=viewer.id).on_conflict_do_nothing())
        db.commit()


@router.put("/stories/{story_id}/like", status_code=204)
def like_story(story_id: int, db: Db, viewer: Viewer, liked: bool = True):
    story = get_story(db, viewer, story_id)
    if story.user_id == viewer.id:
        raise HTTPException(400, "This is your own story.")
    db.execute(
        insert(StoryView).values(story_id=story.id, user_id=viewer.id, liked=liked)
        .on_conflict_do_update(index_elements=["story_id", "user_id"], set_={"liked": liked})
    )
    (notify if liked else forget)(db, story.user_id, viewer, "story_like", story_id=story.id)
    db.commit()
    ping(story.user_id)


@router.get("/stories/{story_id}/viewers", response_model=list[schemas.StoryViewer])
def viewers(story_id: int, db: Db, viewer: Viewer):
    story = own_story(db, viewer, story_id)
    rows = db.execute(
        select(User, StoryView.liked).join(StoryView, StoryView.user_id == User.id)
        .where(StoryView.story_id == story.id, User.id.not_in(blocked_ids(viewer.id)))
        .order_by(StoryView.liked.desc(), StoryView.created_at.desc()).limit(200)
    ).all()
    people = views.minis(db, viewer, [r[0] for r in rows])
    return [{"user": user, "liked": row[1]} for user, row in zip(people, rows)]


@router.delete("/stories/{story_id}", status_code=204)
def delete_story(story_id: int, db: Db, viewer: Viewer):
    story = own_story(db, viewer, story_id)
    files = (story.media.path, story.media.thumb_path)
    db.execute(delete(Media).where(Media.id == story.media_id))  # takes the story with it
    db.execute(
        delete(Highlight).where(Highlight.user_id == viewer.id, Highlight.id.not_in(select(HighlightStory.highlight_id)))
    )
    db.commit()
    storage.remove(*files)


# Highlights

def highlight_out(db: Db, rows: list[Highlight]) -> list[schemas.HighlightOut]:
    links = db.execute(
        select(HighlightStory.highlight_id, Story.id, Media.thumb_path)
        .join(Story, Story.id == HighlightStory.story_id).join(Media, Media.id == Story.media_id)
        .where(HighlightStory.highlight_id.in_([h.id for h in rows])).order_by(Story.id)
    ).all()
    result = []
    for h in rows:
        mine = [link for link in links if link[0] == h.id]
        cover = next((thumb for _, _, thumb in mine if thumb), None)
        result.append(schemas.HighlightOut(id=h.id, title=h.title, cover=storage.url(cover), story_ids=[i for _, i, _ in mine]))
    return result


def own_highlight(db: Db, viewer: User, highlight_id: int) -> Highlight:
    row = db.get(Highlight, highlight_id)
    if row is None or row.user_id != viewer.id:
        raise HTTPException(404, "That highlight is no longer there.")
    return row


def fill(db: Db, viewer: User, highlight: Highlight, story_ids: list[int]) -> None:
    owned = set(db.scalars(select(Story.id).where(Story.user_id == viewer.id, Story.id.in_(story_ids))))
    if owned != set(story_ids):
        raise HTTPException(400, "Highlights can only use your own stories.")
    db.execute(delete(HighlightStory).where(HighlightStory.highlight_id == highlight.id))
    db.execute(insert(HighlightStory).values([{"highlight_id": highlight.id, "story_id": i} for i in owned]))


@router.get("/users/{username}/highlights", response_model=list[schemas.HighlightOut])
def highlights(username: str, db: Db, viewer: Viewer):
    user = get_user(db, viewer, username)
    if not may_view(db, viewer, user):
        return []
    return highlight_out(db, db.scalars(select(Highlight).where(Highlight.user_id == user.id).order_by(Highlight.id.desc())).all())


@router.get("/highlights/{highlight_id}", response_model=schemas.StoryGroup)
def open_highlight(highlight_id: int, db: Db, viewer: Viewer):
    inside = select(HighlightStory.story_id).where(HighlightStory.highlight_id == highlight_id)
    rows = db.scalars(visible_stories(viewer.id).where(Story.id.in_(inside)).order_by(Story.id)).all()
    if not rows:
        raise HTTPException(404, "That highlight is no longer there.")
    return grouped(db, viewer, rows)[0]


@router.post("/highlights", status_code=201, response_model=schemas.HighlightOut)
def add_highlight(body: schemas.HighlightIn, db: Db, viewer: Viewer):
    row = Highlight(user_id=viewer.id, title=body.title)
    db.add(row)
    db.flush()
    fill(db, viewer, row, body.story_ids)
    db.commit()
    return highlight_out(db, [row])[0]


@router.put("/highlights/{highlight_id}", response_model=schemas.HighlightOut)
def update_highlight(highlight_id: int, body: schemas.HighlightIn, db: Db, viewer: Viewer):
    row = own_highlight(db, viewer, highlight_id)
    row.title = body.title
    fill(db, viewer, row, body.story_ids)
    db.commit()
    return highlight_out(db, [row])[0]


@router.delete("/highlights/{highlight_id}", status_code=204)
def delete_highlight(highlight_id: int, db: Db, viewer: Viewer):
    db.delete(own_highlight(db, viewer, highlight_id))
    db.commit()
