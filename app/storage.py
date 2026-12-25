"""Uploaded files. Swap this module to move uploads to cloud storage."""
import uuid
from io import BytesIO
from pathlib import Path
from typing import BinaryIO

from fastapi import HTTPException
from PIL import Image, ImageOps, UnidentifiedImageError

from .config import settings

MAX_PIXELS = 60_000_000
FORMATS = ("JPEG", "PNG", "WEBP", "GIF")
CHUNK = 1024 * 1024


def media_dir() -> Path:
    settings.media_dir.mkdir(parents=True, exist_ok=True)
    return settings.media_dir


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
        image = ImageOps.exif_transpose(image)
        if image.mode in ("RGBA", "LA", "P", "PA"):
            image = image.convert("RGBA")
            backdrop = Image.new("RGBA", image.size, "white")
            image = Image.alpha_composite(backdrop, image)
        return image.convert("RGB")
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise HTTPException(415, "That photo can't be read. Use a JPEG, PNG, WebP or GIF.") from None


def _write(image: Image.Image, longest: int) -> str:
    """Saves a fresh JPEG, which also leaves GPS and camera details behind."""
    copy = image.copy()
    copy.thumbnail((longest, longest), Image.Resampling.LANCZOS)
    name = f"{uuid.uuid4().hex}.jpg"
    copy.save(media_dir() / name, "JPEG", quality=86, optimize=True, progressive=True)
    return name


def save_image(file: BinaryIO) -> dict:
    image = _open(file)
    scale = min(1, 1600 / max(image.size))
    return {
        "kind": "image",
        "path": _write(image, 1600),
        "thumb_path": _write(image, 640),
        "width": max(1, round(image.width * scale)),
        "height": max(1, round(image.height * scale)),
    }


def save_avatar(file: BinaryIO) -> str:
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
    cover = _open(poster) if poster else None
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
    return {
        "kind": "video",
        "path": name,
        "thumb_path": _write(cover, 640) if cover else None,
        "width": cover.width if cover else None,
        "height": cover.height if cover else None,
    }


def remove(*paths: str | None) -> None:
    for path in paths:
        if path:
            (media_dir() / path).unlink(missing_ok=True)
