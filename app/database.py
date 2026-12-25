from sqlalchemy import URL, create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import settings


def database_url(name: str | None = None) -> URL:
    return URL.create(
        "postgresql+psycopg2",
        username=settings.database_username,
        password=settings.database_password,
        host=settings.database_hostname,
        port=int(settings.database_port),
        database=name or settings.database_name,
        query={"sslmode": settings.database_sslmode},
    )


engine = create_engine(database_url(), pool_pre_ping=True)
SessionLocal = sessionmaker(autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
