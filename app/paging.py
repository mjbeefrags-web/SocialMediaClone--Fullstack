from typing import Annotated

from fastapi import Depends, Query
from sqlalchemy import Select
from sqlalchemy.orm import Session

from .database import get_db
from .models import User
from .oauth2 import get_current_user

Db = Annotated[Session, Depends(get_db)]
Viewer = Annotated[User, Depends(get_current_user)]
Cursor = Annotated[int | None, Query(ge=0)]
SIZE = 18


def newest(db: Session, query: Select, column, cursor: int | None, size: int = SIZE):
    """Newest first. The cursor is the last id already shown, so new items never shift a page."""
    if cursor is not None:
        query = query.where(column < cursor)
    rows = db.scalars(query.order_by(column.desc()).limit(size + 1)).unique().all()
    page = rows[:size]
    return page, page[-1].id if len(rows) > size else None


def offset(db: Session, query: Select, cursor: int | None, size: int = SIZE):
    """For lists sorted by something other than id. The query must already be ordered."""
    start = cursor or 0
    rows = db.scalars(query.offset(start).limit(size + 1)).unique().all()
    return rows[:size], start + size if len(rows) > size else None
