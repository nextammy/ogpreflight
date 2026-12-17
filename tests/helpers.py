"""Build tiny but real image files and HTML pages for tests."""

from __future__ import annotations

import struct
import zlib


def png(width: int, height: int, pad_to: int = 0) -> bytes:
    """A valid one-colour PNG. ``pad_to`` adds a text chunk to reach a file size."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + b"\x20\x60\xc0" * width for _ in range(height))
    body = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw, 9))
    )
    end = chunk(b"IEND", b"")
    if pad_to and len(body) + len(end) < pad_to:
        filler = pad_to - len(body) - len(end) - 12
        body += chunk(b"tEXt", b"x" * max(0, filler))
    return body + end


def gif(width: int, height: int) -> bytes:
    return b"GIF89a" + struct.pack("<HH", width, height) + b"\x00\x00\x00" + b"\x3b"


def jpeg(width: int, height: int, app_bytes: int = 20) -> bytes:
    app0 = b"\xff\xe0" + struct.pack(">H", app_bytes + 2) + b"J" * app_bytes
    sof0 = b"\xff\xc0" + struct.pack(">HBHHB", 17, 8, height, width, 3) + b"\x01\x22\x00\x02\x11\x01\x03\x11\x01"
    return b"\xff\xd8" + app0 + sof0 + b"\xff\xd9"


def webp_vp8x(width: int, height: int) -> bytes:
    payload = b"\x00\x00\x00\x00" + (width - 1).to_bytes(3, "little") + (height - 1).to_bytes(3, "little")
    return b"RIFF" + struct.pack("<I", 4 + 8 + len(payload)) + b"WEBP" + b"VP8X" + struct.pack("<I", len(payload)) + payload


def webp_vp8l(width: int, height: int) -> bytes:
    bits = (width - 1) | ((height - 1) << 14)
    payload = b"\x2f" + struct.pack("<I", bits)
    return b"RIFF" + struct.pack("<I", 4 + 8 + len(payload)) + b"WEBP" + b"VP8L" + struct.pack("<I", len(payload)) + payload


def webp_vp8(width: int, height: int) -> bytes:
    payload = b"\x00\x00\x00" + b"\x9d\x01\x2a" + struct.pack("<HH", width, height) + b"\x00" * 4
    return b"RIFF" + struct.pack("<I", 4 + 8 + len(payload)) + b"WEBP" + b"VP8 " + struct.pack("<I", len(payload)) + payload


GOOD_HEAD = """<!doctype html>
<html lang="en"><head>
<title>{title}</title>
<link rel="canonical" href="https://example.com{path}">
<meta property="og:type" content="website">
<meta property="og:url" content="https://example.com{path}">
<meta property="og:title" content="{title}">
<meta property="og:description" content="A short description of the page.">
<meta property="og:image" content="{image}">
<meta property="og:image:alt" content="A blue rectangle">
<meta name="twitter:card" content="summary_large_image">
</head><body><p>Hello</p></body></html>
"""


def good_page(path: str = "/", title: str = "Hello world", image: str = "https://example.com/og.png") -> str:
    return GOOD_HEAD.format(path=path, title=title, image=image)
