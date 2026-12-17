"""Turn scan results into text, JSON, GitHub annotations or an HTML preview."""

from __future__ import annotations

import html
import json
import os
from typing import Dict, List, Optional, TextIO
from urllib.parse import urlsplit

from . import __version__
from .rules import ERROR, INFO, WARNING
from .scanner import QUIET_SKIPS, PageResult


def count(results: List[PageResult]) -> Dict[str, int]:
    totals = {ERROR: 0, WARNING: 0, INFO: 0, "pages": 0, "skipped": 0, "clean": 0}
    for result in results:
        if result.skipped:
            totals["skipped"] += 1
            continue
        totals["pages"] += 1
        for finding in result.findings:
            totals[finding.severity] += 1
        if not any(f.severity in (ERROR, WARNING) for f in result.findings):
            totals["clean"] += 1
    return totals


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def summary_line(totals: Dict[str, int]) -> str:
    line = (
        f"{_plural(totals[ERROR], 'error')}, {_plural(totals[WARNING], 'warning')} "
        f"across {_plural(totals['pages'], 'page')}"
    )
    if totals["skipped"]:
        line += f" ({totals['skipped']} skipped)"
    return line + "."


# Text

class _Style:
    def __init__(self, stream: TextIO, enabled: Optional[bool] = None) -> None:
        if enabled is None:
            enabled = stream.isatty() and "NO_COLOR" not in os.environ
        self.enabled = enabled

    def __call__(self, text: str, code: str) -> str:
        return f"\033[{code}m{text}\033[0m" if self.enabled else text


_COLORS = {ERROR: "31", WARNING: "33", INFO: "36"}


def write_text(results: List[PageResult], stream: TextIO, verbose: bool = False,
               color: Optional[bool] = None) -> None:
    style = _Style(stream, color)
    shown_severities = (ERROR, WARNING, INFO) if verbose else (ERROR, WARNING)
    width = max((len(f.rule) for r in results for f in r.findings), default=0)
    for result in results:
        if result.skipped:
            if verbose or result.skipped not in QUIET_SKIPS:
                stream.write(f"{style(result.label, '1')}  {style('skipped: ' + result.skipped, '2')}\n")
            continue
        findings = [f for f in result.findings if f.severity in shown_severities]
        if not findings:
            if verbose:
                stream.write(f"{style(result.label, '1')}  {style('ok', '32')}\n")
            continue
        stream.write(style(result.label, "1") + "\n")
        for finding in findings:
            sev = style(f"{finding.severity:<7}", _COLORS[finding.severity])
            stream.write(f"  {sev}  {finding.rule:<{width}}  {finding.message}\n")
        stream.write("\n")
    totals = count(results)
    line = summary_line(totals)
    if totals[ERROR]:
        line = style(line, "31")
    elif totals[WARNING]:
        line = style(line, "33")
    else:
        line = style(line, "32")
    stream.write(line + "\n")


# JSON

def to_dict(results: List[PageResult]) -> dict:
    pages = []
    for result in results:
        entry = {"page": result.label, "location": result.location, "skipped": result.skipped}
        if result.meta is not None and not result.skipped:
            entry["title"] = _title(result)
            entry["description"] = _description(result)
            entry["images"] = [
                {
                    "tag": image.source_tag,
                    "url": image.url,
                    "kind": image.kind,
                    "local_path": image.local_path,
                    "format": image.info.format if image.info else None,
                    "width": image.info.width if image.info else None,
                    "height": image.info.height if image.info else None,
                    "bytes": image.info.size_bytes if image.info else None,
                    "error": image.error,
                }
                for image in result.images
            ]
            entry["findings"] = [
                {"rule": f.rule, "severity": f.severity, "message": f.message} for f in result.findings
            ]
        pages.append(entry)
    return {"tool": "ogpreflight", "version": __version__, "summary": count(results), "pages": pages}


def write_json(results: List[PageResult], stream: TextIO) -> None:
    json.dump(to_dict(results), stream, indent=2)
    stream.write("\n")


# GitHub Actions

def _gh_escape(text: str, prop: bool = False) -> str:
    text = text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    if prop:
        text = text.replace(":", "%3A").replace(",", "%2C")
    return text


def write_github(results: List[PageResult], stream: TextIO, verbose: bool = False) -> None:
    levels = {ERROR: "error", WARNING: "warning", INFO: "notice"}
    for result in results:
        if result.skipped:
            continue
        for finding in result.findings:
            if finding.severity == INFO and not verbose:
                continue
            props = []
            if not result.is_remote:
                props.append("file=" + _gh_escape(os.path.relpath(result.location).replace(os.sep, "/"), True))
            props.append("title=" + _gh_escape(f"ogpreflight {finding.rule}", True))
            stream.write(f"::{levels[finding.severity]} {','.join(props)}::{_gh_escape(finding.message)}\n")
    stream.write(summary_line(count(results)) + "\n")
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        try:
            with open(summary_path, "a", encoding="utf-8") as fh:
                fh.write(_markdown_summary(results))
        except OSError:
            pass


def _markdown_summary(results: List[PageResult]) -> str:
    totals = count(results)
    lines = ["## Link preview check", "", summary_line(totals), ""]
    rows = [(r.label, f) for r in results if not r.skipped for f in r.findings if f.severity != INFO]
    if rows:
        lines += ["| Page | Level | Rule | Problem |", "| --- | --- | --- | --- |"]
        for label, f in rows[:200]:
            msg = f.message.replace("|", "\\|")
            lines.append(f"| `{label}` | {f.severity} | `{f.rule}` | {msg} |")
        if len(rows) > 200:
            lines.append(f"| | | | and {len(rows) - 200} more |")
    return "\n".join(lines) + "\n\n"


# HTML preview

def _title(result: PageResult) -> str:
    meta = result.meta
    return meta.first("og:title") or meta.first("twitter:title") or meta.title or ""


def _description(result: PageResult) -> str:
    meta = result.meta
    return meta.first("og:description") or meta.first("twitter:description") or ""


def _domain(result: PageResult) -> str:
    meta = result.meta
    for url in (meta.first("og:url"), meta.canonical, result.location if result.is_remote else None):
        if url and urlsplit(url).netloc:
            return urlsplit(url).netloc
    return ""


def _image_src(result: PageResult, report_dir: str) -> Optional[str]:
    for image in result.images:
        if image.error or (image.info and image.info.format not in ("png", "jpeg", "gif", "webp")):
            continue
        if image.kind == "local" and image.local_path:
            return os.path.relpath(image.local_path, report_dir).replace(os.sep, "/")
        if image.url.startswith(("http://", "https://")):
            return image.url
    return None


_CSS = """
body{font:15px/1.45 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;margin:0;background:#f4f5f7;color:#16181c}
header{padding:24px 32px;background:#fff;border-bottom:1px solid #e3e5e8}
header h1{margin:0 0 4px;font-size:20px} header p{margin:0;color:#5b6270}
main{padding:24px 32px;display:grid;gap:28px}
section{background:#fff;border:1px solid #e3e5e8;border-radius:12px;padding:20px}
section h2{margin:0 0 14px;font-size:15px;font-family:ui-monospace,Menlo,monospace}
.cards{display:flex;flex-wrap:wrap;gap:20px;align-items:flex-start}
.label{font-size:12px;color:#5b6270;margin-bottom:6px;text-transform:uppercase;letter-spacing:.04em}
.large{width:500px;border:1px solid #cfd9de;border-radius:16px;overflow:hidden;background:#fff}
.large .img{aspect-ratio:1.91/1;background:#e7ebee center/cover no-repeat}
.large .txt{padding:10px 14px}
.small{width:500px;display:flex;border:1px solid #cfd9de;border-radius:16px;overflow:hidden;background:#fff}
.small .img{width:130px;min-height:130px;flex:none;background:#e7ebee center/cover no-repeat;border-right:1px solid #cfd9de}
.small .txt{padding:12px 14px;min-width:0}
.domain{color:#536471;font-size:13px}
.t{font-weight:600;margin:2px 0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.d{color:#536471;font-size:14px;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.noimg{display:flex;align-items:center;justify-content:center;color:#8b98a5;font-size:13px}
ul{margin:14px 0 0;padding:0;list-style:none} li{padding:4px 0;font-size:14px}
.sev{display:inline-block;min-width:64px;font-weight:600}
.error .sev{color:#c62828}.warning .sev{color:#b26a00}.info .sev{color:#0277bd}
.ok{color:#2e7d32;font-weight:600;margin-top:12px}
"""


def _card(kind: str, result: PageResult, src: Optional[str]) -> str:
    esc = html.escape
    img = (f'<div class="img" style="background-image:url(\'{esc(src, quote=True)}\')"></div>'
           if src else '<div class="img noimg">no image</div>')
    text = (f'<div class="txt"><div class="domain">{esc(_domain(result))}</div>'
            f'<div class="t">{esc(_title(result)) or "&nbsp;"}</div>'
            f'<div class="d">{esc(_description(result))}</div></div>')
    return f'<div class="{kind}">{img}{text}</div>'


def write_preview(results: List[PageResult], path: str) -> None:
    """Write an HTML page that shows roughly how each page will look when shared."""
    report_dir = os.path.dirname(os.path.abspath(path))
    esc = html.escape
    sections = []
    for result in results:
        if result.skipped or result.meta is None:
            continue
        src = _image_src(result, report_dir)
        card = (result.meta.first("twitter:card") or "").lower()
        cards = [
            '<div><div class="label">Large card (X, LinkedIn, Facebook, Slack)</div>'
            + _card("large", result, src) + "</div>",
            '<div><div class="label">Small card (X summary, some chat apps)</div>'
            + _card("small", result, src) + "</div>",
        ]
        if card == "summary":
            cards.reverse()
        items = "".join(
            f'<li class="{f.severity}"><span class="sev">{f.severity}</span> {esc(f.message)}</li>'
            for f in result.findings
        )
        body = f"<ul>{items}</ul>" if items else '<div class="ok">No problems found.</div>'
        sections.append(
            f'<section><h2>{esc(result.label)}</h2><div class="cards">{"".join(cards)}</div>{body}</section>'
        )
    totals = count(results)
    doc = (
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
        f"<title>Link preview report</title><style>{_CSS}</style></head><body>"
        f"<header><h1>Link preview report</h1><p>{esc(summary_line(totals))} "
        f"Made by ogpreflight {__version__}. Cards are an approximation; each platform styles its own.</p></header>"
        f"<main>{''.join(sections)}</main></body></html>\n"
    )
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(doc)

