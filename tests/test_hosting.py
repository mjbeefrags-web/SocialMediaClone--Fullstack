"""Settings and storage as they work on a hosted site."""
from io import BytesIO
from pathlib import Path

import pytest
from botocore.exceptions import ClientError
from PIL import Image

from app import storage
from app.config import Settings, settings
from tests.conftest import picture


class Bucket:
    """Stands in for cloud storage."""

    def __init__(self):
        self.files, self.kinds = {}, {}
        self.broken = False

    def upload_file(self, path, bucket, name, ExtraArgs):
        self.files[name] = Path(path).read_bytes()
        self.kinds[name] = ExtraArgs["ContentType"]

    def delete_object(self, Bucket, Key):
        if self.broken:
            raise ClientError({"Error": {"Code": "500"}}, "DeleteObject")
        self.files.pop(Key, None)

    def generate_presigned_url(self, action, Params, ExpiresIn):
        return f"https://storage.example/{Params['Bucket']}/{Params['Key']}?signed"


@pytest.fixture
def bucket(monkeypatch):
    fake = Bucket()
    monkeypatch.setattr(settings, "media_bucket", "uploads")
    monkeypatch.setattr(storage, "_bucket", lambda: fake)
    storage._signed.cache_clear()
    yield fake
    storage._signed.cache_clear()


def test_uploads_go_to_the_bucket_and_leave_nothing_on_disk(bucket, ana):
    before = set(settings.media_dir.iterdir())
    media = ana.share(photos=1)["media"][0]
    name = media["url"].removeprefix("/media/")
    assert Image.open(BytesIO(bucket.files[name])).format == "JPEG"
    assert bucket.kinds[name] == "image/jpeg" and len(bucket.files) == 2
    assert set(settings.media_dir.iterdir()) == before


def test_small_hosts_can_refuse_photos_that_need_too_much_memory(monkeypatch, ana):
    monkeypatch.setattr(settings, "max_image_megapixels", 4)

    def send(**kind):
        return ana.post("media", files={"file": ("big", picture(size=(4000, 3000), **kind), "image/any")})

    assert send(format="PNG").status_code == 413
    assert send(format="JPEG", progressive=True).status_code == 413
    # An ordinary JPEG is read at a reduced size, so the same photo is fine.
    assert send(format="JPEG").status_code == 201


def test_a_bad_video_cover_leaves_nothing_behind(ana):
    before = set(settings.media_dir.iterdir())
    video = b"\x00\x00\x00\x18ftypmp42" + b"0" * 64
    files = {"file": ("clip.mp4", video, "video/mp4"), "poster": ("cover.png", b"not a photo", "image/png")}
    assert ana.post("media", files=files).status_code == 415
    assert set(settings.media_dir.iterdir()) == before


def test_videos_keep_their_type(bucket, ana):
    video = b"\x00\x00\x00\x18ftypmp42" + b"0" * 64
    files = {"file": ("clip.mp4", video, "video/mp4"), "poster": ("cover.png", picture(), "image/png")}
    res = ana.post("media", files=files)
    assert res.status_code == 201, res.text
    name = res.json()["url"].removeprefix("/media/")
    assert bucket.files[name] == video and bucket.kinds[name] == "video/mp4"


def test_upload_addresses_lead_to_a_signed_link(bucket, ana):
    address = ana.share(photos=1)["media"][0]["url"]
    res = ana.get(f"http://testserver{address}", follow_redirects=False)
    assert res.status_code == 302
    assert res.headers["location"] == f"https://storage.example/uploads/{address.removeprefix('/media/')}?signed"
    assert "immutable" not in res.headers["cache-control"]


def test_deleting_a_post_empties_the_bucket_even_if_storage_is_down(bucket, ana):
    first, second = ana.share(photos=2), ana.share(photos=1)
    assert ana.delete(f"posts/{first['id']}").status_code == 204
    assert len(bucket.files) == 2
    bucket.broken = True
    assert ana.delete(f"posts/{second['id']}").status_code == 204


def test_large_jpegs_are_shrunk_in_proportion(ana):
    res = ana.post("media", files={"file": ("big.jpg", picture(size=(6000, 4000), format="JPEG"), "image/jpeg")})
    assert res.status_code == 201, res.text
    assert (res.json()["width"], res.json()["height"]) == (1600, 1067)


def test_one_database_address_replaces_the_separate_settings(monkeypatch):
    for name in ("HOSTNAME", "PORT", "NAME", "USERNAME", "PASSWORD"):
        monkeypatch.delenv(f"DATABASE_{name}", raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql://owl:p%40ss%2Fword@db.example/night?sslmode=require&channel_binding=require")
    monkeypatch.setenv("SECRET_KEY", "x" * 32)
    found = Settings(_env_file=None)
    assert (found.database_username, found.database_password) == ("owl", "p@ss/word")
    assert (found.database_hostname, found.database_port, found.database_name) == ("db.example", "5432", "night")
    assert found.database_sslmode == "require"
