from datetime import timedelta

from fastapi import APIRouter, HTTPException, UploadFile
from sqlalchemy import delete, select

from .. import schemas, storage, views
from ..models import Media
from ..paging import Db, Viewer

router = APIRouter(tags=["Uploads"])


@router.post("/media", status_code=201, response_model=schemas.MediaOut)
def upload(db: Db, viewer: Viewer, file: UploadFile, poster: UploadFile | None = None):
    """Uploads one photo or video. Use the returned id in a post, story or message."""
    stale = db.execute(
        delete(Media).where(Media.attached.is_(False), Media.created_at < views.now() - timedelta(days=1))
        .returning(Media.path, Media.thumb_path)
    ).all()
    db.commit()
    storage.remove(*[path for row in stale for path in row])
    if (file.content_type or "").startswith("video/"):
        saved = storage.save_video(file.file, poster.file if poster else None)
    else:
        saved = storage.save_image(file.file)
    item = Media(owner_id=viewer.id, **saved)
    db.add(item)
    db.commit()
    return views.media(item)


def claim(db: Db, owner_id: int, ids: list[int]) -> list[Media]:
    """Takes the caller's unused uploads, in order. Each upload can only be used once."""
    rows = {
        m.id: m
        for m in db.scalars(
            select(Media).where(Media.id.in_(ids), Media.owner_id == owner_id, Media.attached.is_(False)).with_for_update()
        )
    }
    if len(rows) != len(ids):
        raise HTTPException(400, "One of those uploads is no longer available. Add it again.")
    for item in rows.values():
        item.attached = True
    return [rows[i] for i in ids]
