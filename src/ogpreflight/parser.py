"""Pull the tags that link previews use out of an HTML page."""

from __future__ import annotations

from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Dict, List, Optional


@dataclass
class PageMeta:
    """The preview-related tags found on one page.

    ``tags`` maps a lower-cased property or name (``og:title``,
    ``twitter:card``) to every value it was given, in document order.
    """

    tags: Dict[str, List[str]] = field(default_factory=dict)
    title: Optional[str] = None
    canonical: Optional[str] = None
    refresh: Optional[str] = None
    robots: Optional[str] = None
    is_document: bool = False  # saw <html> or <head>, so not a fragment

    def first(self, key: str) -> Optional[str]:
        values = self.tags.get(key)
        return values[0] if values else None

    def count(self, key: str) -> int:
        return len(self.tags.get(key, ()))

    def has(self, key: str) -> bool:
        return key in self.tags


class _MetaParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.meta = PageMeta()
        self._in_title = False
        self._title_parts: List[str] = []
        self._in_svg = 0

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag == "svg":
            self._in_svg += 1
        if self._in_svg:
            return  # an inline SVG can have its own <title>; ignore it
        attrs = {k.lower(): (v if v is not None else "") for k, v in attrs}
        if tag in ("html", "head"):
            self.meta.is_document = True
        if tag == "meta":
            self._meta(attrs)
        elif tag == "link":
            rel = attrs.get("rel", "").lower().split()
            if "canonical" in rel and self.meta.canonical is None:
                self.meta.canonical = attrs.get("href", "").strip()
        elif tag == "title" and self.meta.title is None:
            self._in_title = True
            self._title_parts = []

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag.lower() == "svg":
            self._in_svg = max(0, self._in_svg - 1)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag == "svg":
            self._in_svg = max(0, self._in_svg - 1)
        elif tag == "title" and self._in_title:
            self._in_title = False
            self.meta.title = " ".join("".join(self._title_parts).split())

    def handle_data(self, data):
        if self._in_title:
            self._title_parts.append(data)

    def _meta(self, attrs):
        content = attrs.get("content")
        http_equiv = attrs.get("http-equiv", "").lower()
        if http_equiv == "refresh":
            self.meta.refresh = content or ""
            return
        # Open Graph uses property=, Twitter documents name=. Many sites mix
        # them up and the platforms accept both, so we do too.
        key = attrs.get("property") or attrs.get("name")
        if not key or content is None:
            return
        key = key.strip().lower()
        if key == "robots":
            self.meta.robots = content
            return
        if key.startswith(("og:", "twitter:", "article:", "fb:")):
            self.meta.tags.setdefault(key, []).append(content.strip())


def parse_html(html: str) -> PageMeta:
    """Parse an HTML document and return its :class:`PageMeta`."""
    parser = _MetaParser()
    parser.feed(html)
    parser.close()
    if parser._in_title:  # unclosed <title>
        parser.meta.title = " ".join("".join(parser._title_parts).split())
    return parser.meta
