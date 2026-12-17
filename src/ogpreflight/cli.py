"""Command line interface."""

from __future__ import annotations

import argparse
import sys
from typing import List, Optional

from . import __version__
from .report import count, write_github, write_json, write_preview, write_text
from .rules import ERROR, RULES, WARNING
from .scanner import DEFAULT_EXCLUDES, Options, scan

EPILOG = """examples:
  ogpreflight dist/                          check every page in a build folder
  ogpreflight _site --base-url https://example.com
  ogpreflight public --preview previews.html see the cards in a browser
  ogpreflight https://example.com/blog/post  check a live page
  ogpreflight dist --format github --strict  for GitHub Actions

exit codes: 0 no errors, 1 errors found (or warnings with --strict), 2 bad usage.
"""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ogpreflight",
        description="Check Open Graph and X (Twitter) card tags in a built site before you deploy.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("targets", nargs="*", metavar="PATH_OR_URL",
                        help="build folders, HTML files or live URLs (default: current folder)")
    parser.add_argument("--base-url", action="append", default=[], metavar="URL",
                        help="the URL your build folder is served at, so absolute image URLs can be "
                             "checked on disk. Repeat for several. Default: taken from each page's og:url "
                             "or canonical link.")
    parser.add_argument("--format", choices=("text", "json", "github"), default="text",
                        help="output format (default: text)")
    parser.add_argument("--preview", metavar="FILE", help="also write an HTML page showing each card")
    parser.add_argument("--strict", action="store_true", help="exit with 1 on warnings too")
    parser.add_argument("--ignore", action="append", default=[], metavar="RULE",
                        help="skip a rule by id; repeat or comma-separate (see --list-rules)")
    parser.add_argument("--exclude", action="append", default=[], metavar="GLOB",
                        help="skip pages matching this glob, relative to the folder (e.g. 'drafts/*')")
    parser.add_argument("--no-default-excludes", action="store_true",
                        help="also check 404.html and 500.html")
    parser.add_argument("--fetch-remote", action="store_true",
                        help="download images hosted on other domains (a CDN, say) to check them")
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="show info notes, clean pages and skipped pages")
    parser.add_argument("--color", choices=("auto", "always", "never"), default="auto")
    parser.add_argument("--list-rules", action="store_true", help="print every rule and exit")
    parser.add_argument("--version", action="version", version=f"ogpreflight {__version__}")
    return parser


def _split(values: List[str]) -> List[str]:
    return [part.strip() for value in values for part in value.split(",") if part.strip()]


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.list_rules:
        width = max(len(rule_id) for rule_id in RULES)
        for rule in RULES.values():
            print(f"{rule.id:<{width}}  {rule.severity:<7}  {rule.summary}")
        return 0

    ignore = _split(args.ignore)
    unknown = [rule_id for rule_id in ignore if rule_id not in RULES]
    if unknown:
        parser.error(f"unknown rule id: {', '.join(unknown)} (see --list-rules)")
    for base in args.base_url:
        if not base.startswith(("http://", "https://")):
            parser.error(f"--base-url must start with http:// or https://, got {base!r}")

    excludes = list(args.exclude) + ([] if args.no_default_excludes else list(DEFAULT_EXCLUDES))
    options = Options(base_urls=args.base_url, excludes=excludes,
                      fetch_remote=args.fetch_remote, ignore=ignore)
    results = scan(args.targets or ["."], options)

    if args.format == "json":
        write_json(results, sys.stdout)
    elif args.format == "github":
        write_github(results, sys.stdout, verbose=args.verbose)
    else:
        color = {"always": True, "never": False}.get(args.color)
        write_text(results, sys.stdout, verbose=args.verbose, color=color)

    if args.preview:
        write_preview(results, args.preview)
        if args.format == "text":
            print(f"Preview written to {args.preview}")

    totals = count(results)
    if totals["pages"] == 0:
        print("No pages were checked. Point ogpreflight at your build folder, an HTML file or a URL.",
              file=sys.stderr)
        return 1
    failed = totals[ERROR] > 0 or (args.strict and totals[WARNING] > 0)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
