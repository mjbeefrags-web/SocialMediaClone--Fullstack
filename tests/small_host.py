"""Uploads the heaviest photos allowed, several at once. CI runs this against a container with little memory."""
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO

import requests
from PIL import Image

site = sys.argv[1]
person = {"email": "load@example.com", "username": "load_test", "password": "only-for-ci-checks"}
token = requests.post(f"{site}/api/auth/register", json=person, timeout=30)
token.raise_for_status()
headers = {"Authorization": f"Bearer {token.json()['access_token']}"}


def photo(size, mode, kind, **save) -> bytes:
    out = BytesIO()
    small = Image.frombytes(mode, (64, 64), os.urandom(64 * 64 * len(mode)))
    small.resize(size, Image.Resampling.BICUBIC).save(out, kind, **save)
    return out.getvalue()


photos = {
    "phone.jpg": photo((8000, 6000), "RGB", "JPEG"),
    "progressive.jpg": photo((4000, 3000), "RGB", "JPEG", progressive=True),
    "transparent.png": photo((4000, 3000), "RGBA", "PNG", compress_level=1),
}


def send(name: str) -> int:
    return requests.post(f"{site}/api/media", headers=headers, files={"file": (name, photos[name])}, timeout=180).status_code


with ThreadPoolExecutor(9) as pool:
    results = list(pool.map(send, list(photos) * 3))
print({name: f"{len(data) / 1e6:.1f} MB" for name, data in photos.items()}, results)
sys.exit(any(status != 201 for status in results))
