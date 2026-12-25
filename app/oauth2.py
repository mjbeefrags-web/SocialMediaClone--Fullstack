from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from .config import settings
from .database import get_db
from .models import User

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="api/auth/login")
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


def create_access_token(user: User) -> str:
    expires = datetime.now(timezone.utc) + timedelta(minutes=settings.access_token_expire_minutes)
    claims = {"user_id": user.id, "v": user.token_version, "exp": expires}
    return jwt.encode(claims, settings.secret_key, algorithm=settings.algorithm)


def user_from_token(token: str, db: Session) -> User | None:
    """The account a token belongs to, or None if it is invalid, expired or signed out."""
    try:
        claims = jwt.decode(token, settings.secret_key, algorithms=[settings.algorithm])
        user = db.get(User, int(claims["user_id"]))
    except (JWTError, KeyError, TypeError, ValueError):
        return None
    return user if user and claims.get("v") == user.token_version else None


def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> User:
    user = user_from_token(token, db)
    if user is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Please sign in again.", headers={"WWW-Authenticate": "Bearer"}
        )
    return user
