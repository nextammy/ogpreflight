"""Find pages, work out where their preview images live, and check them."""

from __future__ import annotations

import fnmatch
import os
import posixpath
from dataclasses import dataclass, field
from typing import Iterable, Iterator, List, Optional, Sequence, Tuple
from urllib.parse import unquote, urljoin, urlsplit

from . import __version__
from .images import ImageInfo, probe, probe_file
from .parser import PageMeta, parse_html
from .rules import MAX_IMAGE_BYTES, Finding, ResolvedImage, check_page

USER_AGENT = f"ogpreflight/{__version__} (+https://github.com/nextammy/ogpreflight)"
HTML_EXTENSIONS = (".html", ".htm")
IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".avif", ".ico", ".bmp")
SKIP_DIRS = {".git", "node_modules", ".svn", ".hg", "__pycache__"}
DEFAULT_EXCLUDES = ("404.html", "500.html", "*/404.html", "*/500.html")
MAX_HTML_BYTES = 5 * 1024 * 1024
TIMEOUT = 15
SKIP_REDIRECT = "redirect page"
SKIP_FRAGMENT = "HTML fragment, not a full page"
QUIET_SKIPS = (SKIP_REDIRECT, SKIP_FRAGMENT)  # expected; only shown with --verbose


@dataclass
class Options:
    base_urls: Sequence[str] = ()
    excludes: Sequence[str] = DEFAULT_EXCLUDES
    fetch_remote: bool = False
    ignore: Sequence[str] = ()


@dataclass
class PageResult:
    label: str  # what we show the user: a path relative to the scan root, or a URL
    location: str  # absolute file path or URL
    meta: Optional[PageMeta] = None
    images: List[ResolvedImage] = field(default_factory=list)
    findings: List[Finding] = field(default_factory=list)
    skipped: Optional[str] = None  # reason the page was not checked
    is_remote: bool = False


class FetchError(Exception):
    pass


# Discovery

def is_url(target: str) -> bool:
    return target.startswith(("http://", "https://"))


def iter_html_files(root: str, excludes: Sequence[str]) -> Iterator[str]:
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            if not name.lower().endswith(HTML_EXTENSIONS):
                continue
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, root).replace(os.sep, "/")
            if any(fnmatch.fnmatch(rel, pattern) for pattern in excludes):
                continue
            yield path


# Network

def fetch(url: str, limit: int) -> Tuple[bytes, Optional[int], str]:
    """GET ``url`` and return (body up to ``limit`` bytes, declared size, final URL)."""
    import urllib.error
    import urllib.request

    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            declared = response.headers.get("Content-Length")
            body = response.read(limit + 1)
            return body, int(declared) if declared and declared.isdigit() else None, response.geturl()
    except urllib.error.HTTPError as exc:
        raise FetchError(f"HTTP {exc.code}") from None
    except (urllib.error.URLError, OSError, ValueError) as exc:
        reason = getattr(exc, "reason", exc)
        raise FetchError(str(reason)) from None


def fetch_image(url: str) -> ImageInfo:
    body, declared, _ = fetch(url, MAX_IMAGE_BYTES + 1)
    size = declared if declared is not None else len(body)
    if declared is None and len(body) > MAX_IMAGE_BYTES:
        size = len(body)  # at least this big; enough to trip the limit
    return probe(body, size)


# Image resolution

def _image_candidates(meta: PageMeta) -> List[Tuple[str, str]]:
    og = meta.first("og:image") or meta.first("og:image:url") or meta.first("og:image:secure_url")
    tw = meta.first("twitter:image") or meta.first("twitter:image:src")
    found: List[Tuple[str, str]] = []
    if og:
        found.append(("og:image", og))
    if tw and tw != og:
        found.append(("twitter:image", tw))
    return found


def _site_prefixes(meta: PageMeta, options: Options) -> List[Tuple[str, str]]:
    """(host, path prefix) pairs whose URLs map onto the build folder."""
    prefixes = []
    for base in options.base_urls:
        parts = urlsplit(base)
        if parts.netloc:
            path = parts.path if parts.path.endswith("/") else parts.path + "/"
            prefixes.append((parts.netloc.lower(), path))
    if not prefixes:
        # No --base-url: trust the page's own idea of where it lives.
        for url in (meta.first("og:url"), meta.canonical):
            if url and urlsplit(url).netloc:
                prefixes.append((urlsplit(url).netloc.lower(), "/"))
    return prefixes


def _probe_local(path: str, image: ResolvedImage, shown: str, root: str) -> None:
    image.kind = "local"
    image.local_path = path
    real_root = os.path.abspath(root)
    if os.path.commonpath([real_root, os.path.abspath(path)]) != real_root:
        image.error = f"{image.source_tag} points to {shown}, which is outside the build folder."
    elif os.path.isfile(path):
        image.info = probe_file(path)
    else:
        image.error = f"{image.source_tag} points to {shown}, which is not in the build output."


def resolve_local_image(source_tag: str, url: str, page_path: str, root: str,
                        meta: PageMeta, options: Options) -> ResolvedImage:
    image = ResolvedImage(url=url, source_tag=source_tag)
    absolute = "https:" + url if url.startswith("//") else url
    parts = urlsplit(absolute)

    if parts.scheme in ("http", "https") and parts.netloc:
        host = parts.netloc.lower()
        for site_host, prefix in _site_prefixes(meta, options):
            if host == site_host and (parts.path + "/").startswith(prefix):
                rel = unquote(parts.path[len(prefix):]) if prefix != "/" else unquote(parts.path.lstrip("/"))
                local = os.path.normpath(os.path.join(root, rel))
                if not os.path.isfile(local) and (
                    parts.query or not rel.lower().endswith(IMAGE_EXTENSIONS)
                ):
                    # Probably made on request, like /api/og?title=... Treat as remote.
                    break
                _probe_local(local, image, rel or "/", root)
                return image
        image.kind = "remote"
        if options.fetch_remote:
            try:
                image.info = fetch_image(absolute)
            except FetchError as exc:
                image.error = f"{source_tag} {url} could not be downloaded ({exc})."
        return image

    if parts.scheme and parts.scheme not in ("http", "https"):
        image.error = f"{source_tag} uses an unsupported scheme: {url}"
        return image

    # Relative URL: still check the file so the user gets every problem at once.
    path = unquote(parts.path)
    if path.startswith("/"):
        local = os.path.normpath(os.path.join(root, path.lstrip("/")))
    else:
        local = os.path.normpath(os.path.join(os.path.dirname(page_path), path))
    _probe_local(local, image, path, root)
    return image


def resolve_remote_image(source_tag: str, url: str, page_url: str) -> ResolvedImage:
    image = ResolvedImage(url=url, source_tag=source_tag, kind="remote")
    absolute = urljoin(page_url, url)
    if urlsplit(absolute).scheme not in ("http", "https"):
        image.error = f"{source_tag} uses an unsupported scheme: {url}"
        return image
    try:
        image.info = fetch_image(absolute)
    except FetchError as exc:
        image.error = f"{source_tag} {absolute} could not be downloaded ({exc})."
    return image


# Checking

def _finish(result: PageResult, options: Options) -> PageResult:
    findings = check_page(result.meta, result.images)
    result.findings = [f for f in findings if f.rule not in options.ignore]
    return result


def check_file(path: str, root: str, options: Options) -> PageResult:
    label = posixpath.normpath(os.path.relpath(path, root).replace(os.sep, "/"))
    result = PageResult(label=label, location=os.path.abspath(path))
    with open(path, "rb") as fh:
        raw = fh.read(MAX_HTML_BYTES)
    meta = parse_html(raw.decode("utf-8", errors="replace"))
    result.meta = meta
    if meta.refresh is not None:
        result.skipped = SKIP_REDIRECT
        return result
    if not meta.is_document:
        result.skipped = SKIP_FRAGMENT
        return result
    result.images = [resolve_local_image(tag, url, path, root, meta, options)
                     for tag, url in _image_candidates(meta)]
    return _finish(result, options)


def check_url(url: str, options: Options) -> PageResult:
    result = PageResult(label=url, location=url, is_remote=True)
    try:
        body, _, final_url = fetch(url, MAX_HTML_BYTES)
    except FetchError as exc:
        result.skipped = f"could not load page ({exc})"
        return result
    meta = parse_html(body.decode("utf-8", errors="replace"))
    result.meta = meta
    result.images = [resolve_remote_image(tag, image_url, final_url)
                     for tag, image_url in _image_candidates(meta)]
    return _finish(result, options)


def scan(targets: Iterable[str], options: Options) -> List[PageResult]:
    results: List[PageResult] = []
    for target in targets:
        if is_url(target):
            results.append(check_url(target, options))
        elif os.path.isdir(target):
            for path in iter_html_files(target, options.excludes):
                results.append(check_file(path, target, options))
        elif os.path.isfile(target):
            results.append(check_file(target, os.path.dirname(os.path.abspath(target)), options))
        else:
            results.append(PageResult(label=target, location=target, skipped="no such file or folder"))
    return results
