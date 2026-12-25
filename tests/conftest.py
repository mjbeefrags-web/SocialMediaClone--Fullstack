import tempfile
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import text

from app.config import settings

# Point the whole app at the "<name>_test" database and a temporary upload folder before it loads.
settings.database_name += "_test"
settings.media_bucket = ""
settings.media_dir = Path(tempfile.mkdtemp(prefix="nocturne-test-"))

from app import models  # noqa: E402
from app.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.routers import auth  # noqa: E402

PASSWORD = "test-password-1"


class Person(TestClient):
    """A signed-in account. Paths are relative to /api."""

    def __init__(self, username: str):
        super().__init__(app, base_url="http://testserver/api/")
        self.username = username
        body = {"email": f"{username}@example.com", "username": username, "name": username.title(), "password": PASSWORD}
        res = self.post("auth/register", json=body)
        assert res.status_code == 201, res.text
        self.token = res.json()["access_token"]
        self.headers["Authorization"] = f"Bearer {self.token}"

    def upload(self, color="navy", **extra) -> int:
        res = self.post("media", files={"file": ("photo.png", picture(color, **extra), "image/png")})
        assert res.status_code == 201, res.text
        return res.json()["id"]

    def share(self, content="", photos=1, **extra) -> dict:
        ids = [self.upload() for _ in range(photos)]
        res = self.post("posts", json={"content": content, "media_ids": ids, **extra})
        assert res.status_code == 201, res.text
        return res.json()

    def story(self) -> dict:
        res = self.post("stories", json={"media_id": self.upload(), "caption": "tonight"})
        assert res.status_code == 201, res.text
        return res.json()

    def follow(self, other: "Person") -> str:
        return self.post(f"users/{other.username}/follow").json()["follow"]

    def chat(self, *others: "Person", title="") -> dict:
        res = self.post("conversations", json={"usernames": [o.username for o in others], "title": title})
        assert res.status_code == 200, res.text
        return res.json()

    def say(self, chat_id: int, content="", **extra):
        return self.post(f"conversations/{chat_id}/messages", json={"content": content, **extra})

    def items(self, path: str) -> list[dict]:
        res = self.get(path)
        assert res.status_code == 200, res.text
        return res.json()["items"]


def picture(color="navy", size=(80, 60), format="PNG", **save) -> bytes:
    out = BytesIO()
    Image.new("RGB", size, color).save(out, format, **save)
    return out.getvalue()


@pytest.fixture(scope="session", autouse=True)
def tables():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)


@pytest.fixture(autouse=True)
def clean(tables):
    with engine.begin() as db:
        names = ", ".join(t.name for t in Base.metadata.sorted_tables)
        db.execute(text(f"truncate {names} restart identity cascade"))
    auth._failures.clear()


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


@pytest.fixture
def client():
    return TestClient(app, base_url="http://testserver/api/")


@pytest.fixture
def ana():
    return Person("ana")


@pytest.fixture
def ben():
    return Person("ben")


@pytest.fixture
def cleo():
    return Person("cleo")
