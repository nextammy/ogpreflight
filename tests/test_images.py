import pytest

from helpers import gif, jpeg, png, webp_vp8, webp_vp8l, webp_vp8x
from ogpreflight.images import probe, probe_file


@pytest.mark.parametrize(
    "data, fmt, size",
    [
        (png(1200, 630), "png", (1200, 630)),
        (gif(640, 320), "gif", (640, 320)),
        (jpeg(1200, 630), "jpeg", (1200, 630)),
        (jpeg(800, 418, app_bytes=5000), "jpeg", (800, 418)),
        (webp_vp8x(1200, 630), "webp", (1200, 630)),
        (webp_vp8l(1024, 512), "webp", (1024, 512)),
        (webp_vp8(300, 157), "webp", (300, 157)),
    ],
)
def test_dimensions(data, fmt, size):
    info = probe(data)
    assert info.format == fmt
    assert (info.width, info.height) == size
    assert info.size_bytes == len(data)


@pytest.mark.parametrize(
    "data, fmt",
    [
        (b'<?xml version="1.0"?>\n<svg xmlns="http://www.w3.org/2000/svg"></svg>', "svg"),
        (b"  <svg viewBox='0 0 1 1'></svg>", "svg"),
        (b"\x00\x00\x00\x1cftypavif\x00\x00\x00\x00", "avif"),
        (b"\x00\x00\x01\x00\x01\x00", "ico"),
        (b"BM\x00\x00", "bmp"),
        (b"<html>not an image</html>", "unknown"),
        (b"", "unknown"),
    ],
)
def test_other_formats(data, fmt):
    info = probe(data)
    assert info.format == fmt
    assert not info.has_dimensions


def test_truncated_headers_do_not_crash():
    for data in (png(10, 10)[:15], gif(5, 5)[:7], jpeg(10, 10)[:12], webp_vp8x(5, 5)[:20]):
        info = probe(data)
        assert not info.has_dimensions


def test_probe_file_reports_real_size(tmp_path):
    path = tmp_path / "big.png"
    path.write_bytes(png(100, 50, pad_to=200_000))
    info = probe_file(str(path))
    assert (info.format, info.width, info.height) == ("png", 100, 50)
    assert info.size_bytes == path.stat().st_size >= 200_000


def test_probe_file_jpeg_with_huge_metadata(tmp_path):
    data = jpeg(640, 480, app_bytes=60_000)
    data = data[:2] + (b"\xff\xe1\xea\x62" + b"E" * 60_000) + data[2:]  # extra 60 KB EXIF-like block
    path = tmp_path / "photo.jpg"
    path.write_bytes(data)
    info = probe_file(str(path))
    assert (info.width, info.height) == (640, 480)
