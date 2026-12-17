# ogpreflight

**An agent skill that finds and fixes broken link previews on your site.** Your coding agent (Claude Code, Codex, Cursor) builds the site, checks every page's Open Graph and X card tags against the real image files, fixes the templates and checks again. Also works as a plain CLI and a GitHub Action.

[Website](https://nextammy.github.io/ogpreflight/) · [Install](#three-ways-to-use-it) · [Checks](#what-it-checks) · [GitHub Action](#use-it-in-github-actions)

![Before: a link with no picture and three errors. After: a large card with an image.](https://raw.githubusercontent.com/nextammy/ogpreflight/main/docs/hero.png)

You usually find out a link preview is broken after you post the link. By then X, LinkedIn and Facebook have cached the bad card. `ogpreflight` reads the HTML and the real image files you are about to ship and tells you, page by page, what will go wrong: no `og:image`, an image that is not in the build, a relative URL crawlers ignore, an SVG no platform shows, a picture that is too small or the wrong shape, a title that gets cut off, and more: [28 checks in all](#what-it-checks).

Built for people who ship static or pre-rendered sites (Astro, Next.js export, Hugo, Jekyll, Eleventy, VitePress, MkDocs) and want every page to share well. Offline, zero dependencies, about a second for a whole site.

## Three ways to use it

**In your coding agent.** The skill builds your site, runs the check, fixes the templates and checks again.

```bash
npx skills add nextammy/ogpreflight
```

Or in Claude Code: `/plugin marketplace add nextammy/ogpreflight` then `/plugin install ogpreflight`. Then ask: *"check my link previews before I deploy"*.

**In your terminal.**

```bash
pipx install ogpreflight     # or: pip install ogpreflight, or: uvx ogpreflight dist/
ogpreflight dist/
```

**In CI.** Broken cards fail the pull request, with annotations on the files.

```yaml
- uses: nextammy/ogpreflight@v0.1.0
  with:
    path: dist
```

## What you see

```text
$ ogpreflight dist/

about.html
  error    image-unsupported-format  Image is SVG. Previews only show JPEG, PNG, WebP or GIF.

pricing.html
  error    image-url-relative        og:image is "/img/pricing-thumb.png". Crawlers do not resolve relative paths; use a full https:// URL.
  error    image-too-small           Image is 160x160. Facebook ignores images under 200x200; use 1200x630.
  warning  title-too-long            Title is 78 characters; X and LinkedIn cut it off after about 70.
  warning  image-aspect-ratio        Image is 160x160 (ratio 1.00:1). Cards expect 1.91:1, like 1200x630, so it will be cropped.

blog/launch/index.html
  error    image-not-found           og:image points to img/launch-cover.png, which is not in the build output.
  warning  twitter-card-missing      No twitter:card. X will show a small thumbnail card. Add <meta name="twitter:card" content="summary_large_image">.

4 errors, 3 warnings across 4 pages.
```

That is the real output for [`examples/demo-site`](examples/demo-site). Add `--preview previews.html` to see every page's card in your browser.

## How it is different

| | ogpreflight | Online card checkers | Live URL checkers |
| --- | --- | --- | --- |
| Works before deploy, on your build folder | Yes | No | No |
| Checks every page at once | Yes | One URL at a time | Usually one URL |
| Reads real image size, format and file size | Yes | Some | Some |
| Fails CI with file annotations | Yes | No | Some |
| Fixes the problems for you | With the agent skill | No | No |

X's own Card Validator no longer shows a preview, so there is no official way to test an X card before you post.

## Install the CLI

Python 3.9 or newer. No other dependencies.

```bash
pipx install ogpreflight
# or
pip install ogpreflight
# or run it without installing
uvx ogpreflight dist/
```

You can also run it from a clone without installing: `python -m ogpreflight` from the `src` folder.

## Usage

Point it at your build folder:

```bash
ogpreflight dist/
```

| Framework | Build folder |
| --- | --- |
| Astro, Vite, VitePress | `dist/` |
| Next.js static export | `out/` |
| Hugo, Gatsby | `public/` |
| Jekyll, Eleventy | `_site/` |
| SvelteKit (static adapter) | `build/` |
| MkDocs | `site/` |

More examples:

```bash
# Tell it where the folder is served, if og:url is not set on every page
ogpreflight _site --base-url https://example.com

# A GitHub Pages project site served from a sub path
ogpreflight dist --base-url https://you.github.io/my-project/

# See every card in your browser
ogpreflight public --preview previews.html

# Check images on a CDN or another domain too
ogpreflight dist --fetch-remote

# Check a live page
ogpreflight https://example.com/blog/my-post

# Fail on warnings as well as errors, and skip a rule
ogpreflight dist --strict --ignore og-type-missing

# Machine readable
ogpreflight dist --format json > previews.json
```

### How images are found

For each page, `ogpreflight` reads `og:image` (and `twitter:image` if it points somewhere else) and works out where that file is:

1. If the image URL is on your site (same host as `--base-url`, or as the page's own `og:url` or canonical link), it looks for the file in the build folder and reads its real size and format.
2. If the image is on another domain, it is reported as not checked unless you pass `--fetch-remote`.
3. If the URL looks generated on request (for example `/api/og?title=...`) and is not in the build, it is treated as remote too, not as missing.
4. Relative URLs are an error, because crawlers do not resolve them, but the file is still checked so you see every problem at once.

Only the first few bytes of each image are read. PNG, JPEG, GIF and WebP sizes are read from their headers.

### Preview report

`--preview previews.html` writes one HTML page with a large card and a small card for every page, plus its problems, so you can scan a whole site by eye. The cards are an approximation: each platform styles its own.

## Use it in GitHub Actions

```yaml
name: Link previews
on: [push, pull_request]

jobs:
  previews:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: npm ci && npm run build      # your build step
      - uses: nextammy/ogpreflight@v0.1.0
        with:
          path: dist
          base-url: https://example.com   # optional
          strict: false                   # true to fail on warnings
```

Problems show up as annotations on the pull request, and a summary table is added to the job page.

Action inputs:

| Input | Default | Meaning |
| --- | --- | --- |
| `path` | `.` | Build folder, HTML file or URL to check |
| `base-url` | | URL the folder is served at |
| `strict` | `false` | Fail on warnings too |
| `args` | | Any other options, like `--ignore og-type-missing --fetch-remote` |
| `python-version` | `3.12` | Python used to run the check |

Prefer plain commands? This works in any CI:

```bash
pip install ogpreflight
ogpreflight dist --format github
```

## What it checks

Errors fail the run. Warnings fail it only with `--strict`. Info notes show with `-v`.

| Rule | Level | What it means |
| --- | --- | --- |
| `og-image-missing` | error | No `og:image` or `twitter:image`, so the link shares with no picture |
| `image-not-found` | error | The image is not in the build output, or the URL failed |
| `image-url-relative` | error | Image URL is relative or protocol relative; crawlers need `https://...` |
| `image-unsupported-format` | error | SVG, AVIF, ICO or BMP; previews only show JPEG, PNG, WebP or GIF |
| `image-file-too-large` | error | Over 5 MB, the X and LinkedIn limit |
| `image-too-small` | error | Under 200x200; Facebook and others ignore it |
| `og-title-missing` | error | No `og:title`, no `twitter:title` and no `<title>` |
| `og-url-relative` | error | `og:url` must be absolute |
| `twitter-card-invalid` | error | `twitter:card` is not `summary`, `summary_large_image`, `app` or `player` |
| `empty-content` | error | A preview tag is there but empty |
| `og-title-fallback` | warning | No `og:title`; other sites use `<title>`, X shows no title |
| `og-description-missing` | warning | No description under the title |
| `twitter-card-missing` | warning | X shows a small thumbnail instead of a large card |
| `image-too-small-for-large-card` | warning | Under 300x157, so X downgrades to a small card |
| `image-aspect-ratio` | warning | Far from 1.91:1 (or 1:1 for `summary` cards), so it gets cropped |
| `image-size-mismatch` | warning | `og:image:width`/`height` do not match the real file |
| `image-file-heavy` | warning | Over 1 MB; slow previews, and some chat apps skip it |
| `image-too-many-pixels` | warning | Over 4096 px on a side, the X limit |
| `image-url-insecure` | warning | `http://` image; X drops images that are not https |
| `image-alt-too-long` | warning | Alt text over 420 characters, the X limit |
| `title-too-long` | warning | Over 70 characters, cut off on X and LinkedIn |
| `description-too-long` | warning | Over 200 characters, cut off |
| `og-url-missing` | warning | Shares with tracking parameters may count as different pages |
| `og-url-canonical-mismatch` | warning | `og:url` and the canonical link disagree |
| `duplicate-tag` | warning | A tag that should appear once has different values |
| `image-alt-missing` | info | No `og:image:alt` for screen readers |
| `og-type-missing` | info | Facebook assumes `website` |
| `image-not-checked` | info | Image is on another domain; use `--fetch-remote` |

Run `ogpreflight --list-rules` to print this list.

Pages that are redirects (`<meta http-equiv="refresh">`), HTML fragments with no `<html>` or `<head>`, `404.html` and `500.html` are skipped. Use `--no-default-excludes` to check the error pages and `--exclude 'drafts/*'` to skip more.

## Exit codes

| Code | Meaning |
| --- | --- |
| `0` | No errors (and no warnings, with `--strict`) |
| `1` | Problems found, or no pages to check |
| `2` | Bad command line, like an unknown rule id |

## After you fix a card

Platforms cache cards, so a fixed page can still share with the old preview for a while.

- Facebook: paste the URL into the Sharing Debugger and press "Scrape Again".
- LinkedIn: paste the URL into the Post Inspector.
- X: there is no refresh tool. Adding a harmless query string, like `?v=2`, makes X fetch the card again.

## Limits

- It reads HTML as built. Pages that add their tags with JavaScript in the browser are not seen, and most crawlers do not see them either.
- Image sizes come from file headers. A corrupt image with a valid header will pass.
- Platform rules change. The limits here follow X's card docs, Facebook's sharing guide and LinkedIn's Post Inspector notes as of late 2026. Please open an issue if one has moved.

## Development

```bash
git clone https://github.com/nextammy/ogpreflight
cd ogpreflight
pip install -e . pytest
pytest
```

Ideas and fixes are welcome. Good first contributions: a new rule, a framework in the build folder table, or a smarter preview report. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE)
