"""Read image format and pixel size from file headers, with no dependencies.

Only the first few bytes of a file are needed for PNG, GIF and WebP. JPEG
needs a short walk over its segment markers until the frame header appears.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class ImageInfo:
    """What we could learn about an image."""

    format: str  # "png", "jpeg", "gif", "webp", "svg", "avif", "ico", "bmp" or "unknown"
    width: Optional[int] = None
    height: Optional[int] = None
    size_bytes: Optional[int] = None

    @property
    def has_dimensions(self) -> bool:
        return self.width is not None and self.height is not None


# Formats that the big platforms render in link previews.
SUPPORTED_FORMATS = frozenset({"png", "jpeg", "gif", "webp"})


def probe(data: bytes, size_bytes: Optional[int] = None) -> ImageInfo:
    """Return an :class:`ImageInfo` for the given image bytes.

    ``data`` may be only the start of the file. 64 KB is plenty for nearly
    every real JPEG; the other formats need under 32 bytes.
    """
    if size_bytes is None:
        size_bytes = len(data)

    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return _png(data, size_bytes)
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return _gif(data, size_bytes)
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return _webp(data, size_bytes)
    if data[:3] == b"\xff\xd8\xff":
        return _jpeg(data, size_bytes)
    if data[4:8] == b"ftyp" and data[8:12] in (b"avif", b"avis"):
        return ImageInfo("avif", size_bytes=size_bytes)
    if data[:4] == b"\x00\x00\x01\x00":
        return ImageInfo("ico", size_bytes=size_bytes)
    if data[:2] == b"BM":
        return ImageInfo("bmp", size_bytes=size_bytes)
    head = data[:1024].lstrip().lower()
    if head.startswith(b"<svg") or (head.startswith(b"<?xml") and b"<svg" in head):
        return ImageInfo("svg", size_bytes=size_bytes)
    return ImageInfo("unknown", size_bytes=size_bytes)


def probe_file(path: str) -> ImageInfo:
    """Probe an image on disk, reading only its header."""
    import os

    size = os.path.getsize(path)
    with open(path, "rb") as fh:
        head = fh.read(65536)
        info = probe(head, size)
        if info.format == "jpeg" and not info.has_dimensions and size > len(head):
            # Rare: a JPEG with a huge metadata block before its frame header.
            fh.seek(0)
            info = probe(fh.read(), size)
    return info


def _png(data: bytes, size: int) -> ImageInfo:
    if len(data) >= 24 and data[12:16] == b"IHDR":
        width, height = struct.unpack(">II", data[16:24])
        return ImageInfo("png", width, height, size)
    return ImageInfo("png", size_bytes=size)


def _gif(data: bytes, size: int) -> ImageInfo:
    if len(data) >= 10:
        width, height = struct.unpack("<HH", data[6:10])
        return ImageInfo("gif", width, height, size)
    return ImageInfo("gif", size_bytes=size)


def _webp(data: bytes, size: int) -> ImageInfo:
    chunk = data[12:16]
    try:
        if chunk == b"VP8 " and len(data) >= 30:
            # Lossy: frame tag (3 bytes) + start code (3 bytes), then 14 bit sizes.
            width, height = struct.unpack("<HH", data[26:30])
            return ImageInfo("webp", width & 0x3FFF, height & 0x3FFF, size)
        if chunk == b"VP8L" and len(data) >= 25:
            b = data[21:25]
            width = 1 + (((b[1] & 0x3F) << 8) | b[0])
            height = 1 + (((b[3] & 0x0F) << 10) | (b[2] << 2) | ((b[1] & 0xC0) >> 6))
            return ImageInfo("webp", width, height, size)
        if chunk == b"VP8X" and len(data) >= 30:
            width = 1 + int.from_bytes(data[24:27], "little")
            height = 1 + int.from_bytes(data[27:30], "little")
            return ImageInfo("webp", width, height, size)
    except (struct.error, IndexError):
        pass
    return ImageInfo("webp", size_bytes=size)


# Start-of-frame markers that carry the image size. C4 (DHT), C8 (JPG) and
# CC (DAC) are in the same range but are not frame headers.
_SOF_MARKERS = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}


def _jpeg(data: bytes, size: int) -> ImageInfo:
    i = 2
    n = len(data)
    while i < n:
        # Skip any fill bytes before a marker.
        while i < n and data[i] != 0xFF:
            i += 1
        while i < n and data[i] == 0xFF:
            i += 1
        if i >= n:
            break
        marker = data[i]
        i += 1
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            continue  # markers with no length field
        if marker == 0xD9:  # end of image
            break
        if i + 2 > n:
            break
        (length,) = struct.unpack(">H", data[i : i + 2])
        if marker in _SOF_MARKERS:
            if i + 7 <= n:
                height, width = struct.unpack(">HH", data[i + 3 : i + 7])
                return ImageInfo("jpeg", width, height, size)
            break
        i += length
    return ImageInfo("jpeg", size_bytes=size)
