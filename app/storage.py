"""Uploaded files, kept on disk or in S3-compatible storage when MEDIA_BUCKET is set."""
import logging
import mimetypes
import os
import threading
import time
import uuid
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from typing import BinaryIO

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import HTTPException
from PIL import Image, ImageOps, UnidentifiedImageError

from .config import settings

MAX_PIXELS = 60_000_000
LARGEST = 1600  # The longest side of a stored photo.
FORMATS = ("JPEG", "PNG", "WEBP", "GIF")
CHUNK = 1024 * 1024
HOUR = 3600
log = logging.getLogger(__name__)
# Photos take the most memory by far, so they are prepared one at a time.
one_at_a_time = threading.Lock()


def media_dir() -> Path:
    settings.media_dir.mkdir(parents=True, exist_ok=True)
    return settings.media_dir


@lru_cache
def _bucket():
    """The storage client. Address and keys come from the AWS_... environment variables."""
    return boto3.client(
        "s3",
        region_name=os.environ.get("AWS_REGION"),
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
            # Not every S3-compatible service understands the newer optional checksums.
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
        ),
    )


def prepare() -> None:
    """Creates the bucket the first time the app starts with one."""
    if not settings.media_bucket:
        return
    try:
        _bucket().head_bucket(Bucket=settings.media_bucket)
    except ClientError as error:
        if error.response["ResponseMetadata"]["HTTPStatusCode"] != 404:
            raise
        region = os.environ.get("AWS_REGION", "us-east-1")
        # S3 wants every region named except its first one, where naming it is an error.
        place = {} if region == "us-east-1" else {"CreateBucketConfiguration": {"LocationConstraint": region}}
        _bucket().create_bucket(Bucket=settings.media_bucket, **place)


def _publish(name: str) -> str:
    """Moves a file just written to disk into the bucket, if there is one."""
    if settings.media_bucket:
        file = media_dir() / name
        kind = mimetypes.guess_type(name)[0] or "application/octet-stream"
        extra = {"ContentType": kind, "CacheControl": "private, max-age=31536000, immutable"}
        try:
            _bucket().upload_file(str(file), settings.media_bucket, name, ExtraArgs=extra)
        finally:
            file.unlink(missing_ok=True)
    return name


@lru_cache(maxsize=4096)
def _signed(name: str, period: int) -> str:
    return _bucket().generate_presigned_url(
        "get_object", Params={"Bucket": settings.media_bucket, "Key": name}, ExpiresIn=24 * HOUR
    )


def signed_url(name: str) -> str:
    """Stays the same for 12 hours so browsers can reuse what they downloaded, and works for at least 12 more."""
    return _signed(name, int(time.time() // (12 * HOUR)))


def url(path: str | None) -> str | None:
    return f"/media/{path}" if path else None


def _read(file: BinaryIO, limit_mb: int) -> bytes:
    data = file.read(limit_mb * CHUNK + 1)
    if len(data) > limit_mb * CHUNK:
        raise HTTPException(413, f"That file is larger than {limit_mb} MB.")
    return data


def _open(file: BinaryIO) -> Image.Image:
    data = _read(file, settings.max_image_mb)
    try:
        image = Image.open(BytesIO(data), formats=FORMATS)
        if image.width * image.height > MAX_PIXELS:
            raise HTTPException(413, "That photo has too many pixels. Try a smaller one.")
        # Large JPEGs are read at a reduced size, which needs far less memory. Progressive ones don't gain from it.
        if not image.info.get("progressive"):
            image.draft("RGB", tuple(max(1, side * LARGEST // max(image.size)) for side in image.size))
        if image.width * image.height > settings.max_image_megapixels * 1_000_000:
            raise HTTPException(413, "That photo has too many pixels. Try a smaller one.")
        ImageOps.exif_transpose(image, in_place=True)
        if image.mode in ("RGBA", "LA", "P", "PA"):
            image = image if image.mode == "RGBA" else image.convert("RGBA")
            backdrop = Image.new("RGB", image.size, "white")
            backdrop.paste(image, mask=image)
            image = backdrop
        image = image if image.mode == "RGB" else image.convert("RGB")
        # Nothing bigger is ever stored, so let go of the full-size photo right away.
        image.thumbnail((LARGEST, LARGEST), Image.Resampling.LANCZOS)
        return image
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise HTTPException(415, "That photo can't be read. Use a JPEG, PNG, WebP or GIF.") from None


def _write(image: Image.Image, longest: int) -> str:
    """Saves a fresh JPEG, which also leaves GPS and camera details behind."""
    copy = image.copy()
    copy.thumbnail((longest, longest), Image.Resampling.LANCZOS)
    name = f"{uuid.uuid4().hex}.jpg"
    copy.save(media_dir() / name, "JPEG", quality=86, optimize=True, progressive=True)
    return _publish(name)


def save_image(file: BinaryIO) -> dict:
    with one_at_a_time:
        image = _open(file)
        return {
            "kind": "image",
            "path": _write(image, LARGEST),
            "thumb_path": _write(image, 640),
            "width": image.width,
            "height": image.height,
        }


def save_avatar(file: BinaryIO) -> str:
    with one_at_a_time:
        image = _open(file)
        side = min(image.size)
        return _write(ImageOps.fit(image, (side, side)), 400)


def save_video(file: BinaryIO, poster: BinaryIO | None) -> dict:
    head = file.read(12)
    if head[4:8] == b"ftyp":
        suffix = ".mp4"
    elif head[:4] == b"\x1a\x45\xdf\xa3":
        suffix = ".webm"
    else:
        raise HTTPException(415, "That video can't be read. Use an MP4 or WebM.")
    name = f"{uuid.uuid4().hex}{suffix}"
    target, size, limit = media_dir() / name, len(head), settings.max_video_mb * CHUNK
    with target.open("wb") as out:
        out.write(head)
        while chunk := file.read(CHUNK):
            size += len(chunk)
            if size > limit:
                break
            out.write(chunk)
    if size > limit:
        target.unlink(missing_ok=True)
        raise HTTPException(413, f"That video is larger than {settings.max_video_mb} MB.")
    cover = thumb = None
    if poster:
        try:
            with one_at_a_time:
                cover = _open(poster)
                thumb = _write(cover, 640)
        except HTTPException:
            target.unlink(missing_ok=True)
            raise
    return {
        "kind": "video",
        "path": _publish(name),
        "thumb_path": thumb,
        "width": cover.width if cover else None,
        "height": cover.height if cover else None,
    }


def remove(*paths: str | None) -> None:
    for path in paths:
        if not path:
            continue
        if settings.media_bucket:
            try:
                _bucket().delete_object(Bucket=settings.media_bucket, Key=path)
            except (BotoCoreError, ClientError):
                log.exception("Couldn't delete %s from storage", path)
        else:
            (media_dir() / path).unlink(missing_ok=True)
