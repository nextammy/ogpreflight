"""The checks ogpreflight runs on each page.

Limits come from the platforms' own documentation where it exists (X cards,
Facebook sharing, LinkedIn Post Inspector) and from widely reported behaviour
where it does not. Each rule has an id you can pass to ``--ignore``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional
from urllib.parse import urlsplit

from .images import SUPPORTED_FORMATS, ImageInfo
from .parser import PageMeta

ERROR = "error"
WARNING = "warning"
INFO = "info"
SEVERITY_ORDER = {ERROR: 0, WARNING: 1, INFO: 2}

# Limits
MAX_IMAGE_BYTES = 5 * 1024 * 1024  # X and LinkedIn
HEAVY_IMAGE_BYTES = 1024 * 1024  # slow to unfurl; some chat apps skip it
MIN_SIDE = 200  # Facebook ignores images smaller than 200x200
LARGE_CARD_MIN = (300, 157)  # X falls back to a small card below this
MAX_SIDE = 4096  # X cards
TITLE_MAX = 70
DESCRIPTION_MAX = 200
ALT_MAX = 420
LARGE_RATIO = 1.91
SUMMARY_RATIO = 1.0
RATIO_TOLERANCE = 0.12  # how far from the ideal shape before we warn

VALID_TWITTER_CARDS = ("summary", "summary_large_image", "app", "player")


@dataclass(frozen=True)
class Rule:
    id: str
    severity: str
    summary: str


@dataclass(frozen=True)
class Finding:
    rule: str
    severity: str
    message: str


@dataclass
class ResolvedImage:
    """Where a page's preview image points and what we found there."""

    url: str
    source_tag: str  # "og:image" or "twitter:image"
    kind: str = "unresolved"  # "local", "remote" or "unresolved"
    local_path: Optional[str] = None
    info: Optional[ImageInfo] = None
    error: Optional[str] = None  # set when the image could not be read


RULES: Dict[str, Rule] = {}


def _rule(id: str, severity: str, summary: str) -> Rule:
    rule = Rule(id, severity, summary)
    RULES[id] = rule
    return rule


R_TITLE_MISSING = _rule("og-title-missing", ERROR, "No og:title and no <title> to fall back on.")
R_TITLE_FALLBACK = _rule("og-title-fallback", WARNING, "No og:title; platforms fall back to <title>, X shows no title.")
R_DESC_MISSING = _rule("og-description-missing", WARNING, "No og:description or twitter:description.")
R_IMAGE_MISSING = _rule("og-image-missing", ERROR, "No og:image or twitter:image, so the card has no picture.")
R_EMPTY = _rule("empty-content", ERROR, "A preview tag is present but its content is empty.")
R_IMAGE_RELATIVE = _rule("image-url-relative", ERROR, "Image URL is relative; crawlers need an absolute https:// URL.")
R_IMAGE_INSECURE = _rule("image-url-insecure", WARNING, "Image URL uses http://; X drops images that are not https.")
R_IMAGE_NOT_FOUND = _rule("image-not-found", ERROR, "The image file is not in the build output, or the URL failed.")
R_IMAGE_FORMAT = _rule("image-unsupported-format", ERROR, "SVG, AVIF, ICO and BMP images are not shown in previews.")
R_IMAGE_BYTES = _rule("image-file-too-large", ERROR, "Image is over 5 MB, the X and LinkedIn limit.")
R_IMAGE_HEAVY = _rule("image-file-heavy", WARNING, "Image is over 1 MB; previews load slowly and some apps skip it.")
R_IMAGE_SMALL = _rule("image-too-small", ERROR, "Image is under 200x200; Facebook and others ignore it.")
R_IMAGE_SMALL_LARGE = _rule("image-too-small-for-large-card", WARNING, "Under 300x157, so X shows a small card instead.")
R_IMAGE_HUGE = _rule("image-too-many-pixels", WARNING, "Image is wider or taller than 4096 px, the X card limit.")
R_IMAGE_RATIO = _rule("image-aspect-ratio", WARNING, "Image shape is far from the card shape, so it will be cropped.")
R_IMAGE_DIMS = _rule("image-size-mismatch", WARNING, "og:image:width or og:image:height does not match the real image.")
R_ALT_MISSING = _rule("image-alt-missing", INFO, "No og:image:alt or twitter:image:alt for screen readers.")
R_ALT_LONG = _rule("image-alt-too-long", WARNING, "Image alt text is over 420 characters, the X limit.")
R_CARD_MISSING = _rule("twitter-card-missing", WARNING, "No twitter:card, so X shows a small summary card.")
R_CARD_INVALID = _rule("twitter-card-invalid", ERROR, "twitter:card is not summary, summary_large_image, app or player.")
R_TITLE_LONG = _rule("title-too-long", WARNING, "Title is over 70 characters and will be cut off.")
R_DESC_LONG = _rule("description-too-long", WARNING, "Description is over 200 characters and will be cut off.")
R_URL_MISSING = _rule("og-url-missing", WARNING, "No og:url; shares of the same page can split across URLs.")
R_URL_RELATIVE = _rule("og-url-relative", ERROR, "og:url is relative; it must be an absolute URL.")
R_URL_CANONICAL = _rule("og-url-canonical-mismatch", WARNING, "og:url and <link rel=canonical> point to different pages.")
R_DUPLICATE = _rule("duplicate-tag", WARNING, "A tag that should appear once appears more than once.")
R_TYPE_MISSING = _rule("og-type-missing", INFO, "No og:type; Facebook assumes \"website\".")
R_IMAGE_REMOTE = _rule("image-not-checked", INFO, "Image is hosted elsewhere and was not downloaded (use --fetch-remote).")

_SINGLE_TAGS = ("og:title", "og:description", "og:url", "og:type", "twitter:card", "twitter:title", "twitter:description")


def _is_absolute_http(url: str) -> bool:
    parts = urlsplit(url)
    return parts.scheme in ("http", "https") and bool(parts.netloc)


def _norm_url(url: str) -> str:
    parts = urlsplit(url)
    path = parts.path or "/"
    if path != "/" and path.endswith("/"):
        path = path[:-1]
    for index in ("/index.html", "/index.htm"):
        if path.endswith(index):
            path = path[: -len(index)] or "/"
    return f"{parts.scheme.lower()}://{parts.netloc.lower()}{path}"


def _int(value: Optional[str]) -> Optional[int]:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def check_page(meta: PageMeta, images: List[ResolvedImage]) -> List[Finding]:
    """Run every rule on one page and return the findings, worst first.

    ``images`` holds the og:image and, when it points somewhere else, the
    twitter:image. An empty list means the page has no preview image.
    """
    out: List[Finding] = []

    def add(rule: Rule, message: str) -> None:
        out.append(Finding(rule.id, rule.severity, message))

    # Empty tags first, so the checks below can treat empty as missing.
    for key, values in meta.tags.items():
        if any(v == "" for v in values) and not key.startswith(("article:", "fb:")):
            add(R_EMPTY, f"{key} is present but empty.")

    for key in _SINGLE_TAGS:
        if meta.count(key) > 1:
            distinct = list(dict.fromkeys(meta.tags[key]))
            if len(distinct) > 1:
                add(R_DUPLICATE, f"{key} appears {meta.count(key)} times with different values; platforms may pick either.")

    og_title = meta.first("og:title") or None
    tw_title = meta.first("twitter:title") or None
    title = tw_title or og_title or meta.title
    if not og_title:
        if meta.title:
            add(R_TITLE_FALLBACK, f'No og:title. Facebook and LinkedIn will use the page <title> ("{_clip(meta.title)}"), X will show no title.')
        elif not tw_title:
            add(R_TITLE_MISSING, "No og:title, twitter:title or <title>. The card will have no headline.")

    description = meta.first("twitter:description") or meta.first("og:description") or None
    if not (meta.first("og:description") or meta.first("twitter:description")):
        add(R_DESC_MISSING, "No og:description. Most platforms show an empty or scraped line under the title.")

    if title and len(title) > TITLE_MAX:
        add(R_TITLE_LONG, f"Title is {len(title)} characters; X and LinkedIn cut it off after about {TITLE_MAX}.")
    if description and len(description) > DESCRIPTION_MAX:
        add(R_DESC_LONG, f"Description is {len(description)} characters; it is cut off after about {DESCRIPTION_MAX}.")

    # twitter:card
    card = (meta.first("twitter:card") or "").strip().lower()
    if not meta.has("twitter:card"):
        add(R_CARD_MISSING, 'No twitter:card. X will show a small thumbnail card. Add <meta name="twitter:card" content="summary_large_image">.')
    elif card and card not in VALID_TWITTER_CARDS:
        add(R_CARD_INVALID, f'twitter:card is "{card}"; X only accepts {", ".join(VALID_TWITTER_CARDS)}.')
    large_card = card == "summary_large_image"

    # og:url and canonical
    og_url = meta.first("og:url") or None
    if not og_url:
        add(R_URL_MISSING, "No og:url. Shares with tracking parameters may be counted as different pages.")
    elif not _is_absolute_http(og_url):
        add(R_URL_RELATIVE, f'og:url is "{og_url}"; it must be an absolute URL like https://example.com/page.')
    if og_url and meta.canonical and _is_absolute_http(og_url) and _is_absolute_http(meta.canonical):
        if _norm_url(og_url) != _norm_url(meta.canonical):
            add(R_URL_CANONICAL, f"og:url is {og_url} but the canonical link is {meta.canonical}.")

    if not meta.has("og:type"):
        add(R_TYPE_MISSING, 'No og:type. Facebook will treat the page as "website".')

    # Image
    if not images:
        add(R_IMAGE_MISSING, "No og:image or twitter:image. The page will share as a plain link with no picture.")
    for image in images:
        out.extend(_check_image(meta, image, large_card))

    alt = meta.first("twitter:image:alt") or meta.first("og:image:alt")
    if images:
        if not alt:
            add(R_ALT_MISSING, "No og:image:alt. Screen reader users will not know what the image shows.")
        elif len(alt) > ALT_MAX:
            add(R_ALT_LONG, f"Image alt text is {len(alt)} characters; X allows {ALT_MAX}.")

    out.sort(key=lambda f: SEVERITY_ORDER[f.severity])
    return out


def _check_image(meta: PageMeta, image: ResolvedImage, large_card: bool) -> List[Finding]:
    out: List[Finding] = []

    def add(rule: Rule, message: str) -> None:
        out.append(Finding(rule.id, rule.severity, message))

    url = image.url
    parts = urlsplit(url)
    if url.startswith("//"):
        add(R_IMAGE_RELATIVE, f"{image.source_tag} is protocol-relative ({url}). Use a full https:// URL.")
    elif not _is_absolute_http(url):
        add(R_IMAGE_RELATIVE, f'{image.source_tag} is "{url}". Crawlers do not resolve relative paths; use a full https:// URL.')
    elif parts.scheme == "http":
        add(R_IMAGE_INSECURE, f"{image.source_tag} uses http://. X drops images that are not served over https.")

    if image.error:
        add(R_IMAGE_NOT_FOUND, image.error)
        return out
    info = image.info
    if info is None:
        if image.kind == "remote":
            add(R_IMAGE_REMOTE, f"{url} is hosted elsewhere and was not downloaded. Run with --fetch-remote to check it.")
        return out

    if info.format not in SUPPORTED_FORMATS:
        label = info.format.upper() if info.format != "unknown" else "an unrecognised format"
        add(R_IMAGE_FORMAT, f"Image is {label}. Previews only show JPEG, PNG, WebP or GIF.")
        return out

    if info.size_bytes is not None:
        if info.size_bytes > MAX_IMAGE_BYTES:
            add(R_IMAGE_BYTES, f"Image is {_mb(info.size_bytes)}; X and LinkedIn refuse images over 5 MB.")
        elif info.size_bytes > HEAVY_IMAGE_BYTES:
            add(R_IMAGE_HEAVY, f"Image is {_mb(info.size_bytes)}. Aim for under 300 KB; some chat apps skip large preview images.")

    if not info.has_dimensions:
        return out
    w, h = info.width, info.height
    if w < MIN_SIDE or h < MIN_SIDE:
        add(R_IMAGE_SMALL, f"Image is {w}x{h}. Facebook ignores images under {MIN_SIDE}x{MIN_SIDE}; use 1200x630.")
    elif large_card and (w < LARGE_CARD_MIN[0] or h < LARGE_CARD_MIN[1]):
        add(R_IMAGE_SMALL_LARGE, f"Image is {w}x{h}. X needs at least 300x157 for a large card, so it will show a small one.")
    if w > MAX_SIDE or h > MAX_SIDE:
        add(R_IMAGE_HUGE, f"Image is {w}x{h}. X cards accept at most 4096x4096.")

    if h > 0:
        ratio = w / h
        card = (meta.first("twitter:card") or "").strip().lower()
        if card == "summary":
            target, shape = SUMMARY_RATIO, "square (1:1)"
        else:
            target, shape = LARGE_RATIO, "1.91:1, like 1200x630"
        if abs(ratio - target) / target > RATIO_TOLERANCE:
            add(R_IMAGE_RATIO, f"Image is {w}x{h} (ratio {ratio:.2f}:1). Cards expect {shape}, so it will be cropped.")

    declared_w = _int(meta.first("og:image:width"))
    declared_h = _int(meta.first("og:image:height"))
    if image.source_tag == "og:image" and (declared_w or declared_h):
        if (declared_w and declared_w != w) or (declared_h and declared_h != h):
            add(R_IMAGE_DIMS, f"Tags say {declared_w or '?'}x{declared_h or '?'} but the image is {w}x{h}.")
    return out


def _mb(n: int) -> str:
    return f"{n / (1024 * 1024):.1f} MB"


def _clip(text: str, n: int = 60) -> str:
    return text if len(text) <= n else text[: n - 3] + "..."

