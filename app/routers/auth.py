import time
from collections import defaultdict, deque

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from .. import schemas
from ..config import settings
from ..models import User
from ..oauth2 import create_access_token, hash_password, verify_password
from ..paging import Db, Viewer

router = APIRouter(prefix="/auth", tags=["Sign in"])

ATTEMPTS, WINDOW = 10, 300
_failures: dict[str, deque[float]] = defaultdict(deque)


def _visitor(request: Request) -> str:
    forwarded = request.headers.get(settings.client_ip_header) if settings.client_ip_header else None
    return forwarded or (request.client.host if request.client else "")


def _recent_failures(key: str) -> deque[float]:
    failures = _failures[key]
    while failures and failures[0] < time.monotonic() - WINDOW:
        failures.popleft()
    return failures


@router.post("/register", status_code=201, response_model=schemas.Token)
def register(body: schemas.Register, db: Db):
    email = body.email.lower()
    if db.scalar(select(User.id).where(func.lower(User.email) == email)):
        raise HTTPException(409, "An account with that email already exists.")
    if db.scalar(select(User.id).where(User.username == body.username)):
        raise HTTPException(409, "That username is taken.")
    user = User(email=email, username=body.username, name=body.name, password=hash_password(body.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        raise HTTPException(409, "That email or username is taken.") from None
    return schemas.Token(access_token=create_access_token(user))


@router.post("/login", response_model=schemas.Token)
def login(request: Request, db: Db, form: OAuth2PasswordRequestForm = Depends()):
    """`username` can be either the account's username or its email."""
    who = form.username.strip()
    key = f"{_visitor(request)}|{who.lower()}"
    if len(_recent_failures(key)) >= ATTEMPTS:
        raise HTTPException(429, "Too many tries. Wait a few minutes, then try again.")
    user = db.scalar(select(User).where((User.email == who) | (User.username == who.lower()))) or db.scalar(
        select(User).where(func.lower(User.email) == who.lower()).order_by(User.id)
    )
    if user is None or not verify_password(form.password, user.password):
        _failures[key].append(time.monotonic())
        raise HTTPException(403, "That username or password isn't right.")
    _failures.pop(key, None)
    return schemas.Token(access_token=create_access_token(user))


@router.post("/password", response_model=schemas.Token)
def change_password(body: schemas.PasswordChange, db: Db, viewer: Viewer):
    """Signs out every other session and returns a new token for this one."""
    if not verify_password(body.current, viewer.password):
        raise HTTPException(403, "Your current password isn't right.")
    viewer.password = hash_password(body.new)
    viewer.token_version += 1
    db.commit()
    return schemas.Token(access_token=create_access_token(viewer))
