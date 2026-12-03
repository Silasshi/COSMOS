"""Image helpers: JPEG copies, MIME types, base64 payloads and the near-duplicate hash."""

from __future__ import annotations

import base64
import io
from pathlib import Path

from .errors import TransportError

# An edited PNG is 4-6 MB, over the API's image limit; originals are read as JPEG too.
JPEG_QUALITY = 95
MEDIA_TYPES = {"image/jpeg": "image/jpeg", "image/png": "image/png", "image/webp": "image/webp"}
PIL_MIME = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}
MIME_EXT = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}


def jpeg(src: Path, out: Path, quality: int = JPEG_QUALITY) -> Path:
    """A JPEG copy of an image at its own size, made once."""
    from PIL import Image

    if not out.exists():
        with Image.open(src) as im:
            im.convert("RGB").save(out, "JPEG", quality=quality)
    return out


def guess_mime(path: Path) -> str:
    ext = path.suffix.lower()
    return {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}.get(ext, "")


def images_b64(images: list[Path]) -> list[tuple[str, str]]:
    """(media type, base64 data) of each image; an unsupported type is a transport error."""
    out = []
    for img in images:
        media = MEDIA_TYPES.get(guess_mime(img))
        if media is None:
            raise TransportError(f"unsupported image type for {img.name}")
        out.append((media, base64.b64encode(img.read_bytes()).decode("ascii")))
    return out


def diff_hash(blob: bytes, n: int = 16) -> int:
    """16x16 difference hash. The same picture resized, recompressed or cropped by 1%
    stays within about 26 bits; different images of one phenomenon are 59 bits apart or more
    (an 8x8 average hash put distinct rainbows 6 bits apart)."""
    from PIL import Image

    im = Image.open(io.BytesIO(blob)).convert("L").resize((n + 1, n), Image.LANCZOS)
    px = list(im.getdata())
    bits = 0
    for r in range(n):
        for c in range(n):
            bits = (bits << 1) | (1 if px[r * (n + 1) + c] > px[r * (n + 1) + c + 1] else 0)
    return bits
