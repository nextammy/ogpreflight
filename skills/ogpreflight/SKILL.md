---
name: ogpreflight
description: Check and fix link previews (Open Graph and X/Twitter card tags, og:image) on a website before it ships. Use after building a site, before a deploy or launch, when adding a page or blog post, or when the user says a shared link shows no image, the wrong image, a small card, or a cut-off title on X, LinkedIn, Facebook, Slack, Discord or WhatsApp.
---

# ogpreflight: ship pages that share well

Every page a user ships gets shared as a link. This skill makes sure the card that appears on X, LinkedIn, Facebook, Slack, Discord and WhatsApp has a title, a description and a picture that loads, at the right size.

It uses the `ogpreflight` command line tool, which reads the built HTML and the real image files and reports problems by rule id. Do not guess at preview problems from source code alone: run the tool on the build output.

## 1. Get the tool

Use whichever is available, in this order:

```bash
uvx ogpreflight --version
pipx run ogpreflight --version
python3 -m pip install --user ogpreflight && ogpreflight --version
```

If PyPI is not reachable, install from GitHub instead: `pip install git+https://github.com/nextammy/ogpreflight`.

It needs Python 3.9+ and nothing else. Ask the user before installing anything globally if the project has rules about that.

## 2. Build, then check the build output

Run the project's normal build first. Then find the output folder:

| Framework | Folder |
| --- | --- |
| Astro, Vite, VitePress | `dist/` |
| Next.js with `output: "export"` | `out/` |
| Hugo, Gatsby | `public/` |
| Jekyll, Eleventy | `_site/` |
| SvelteKit static adapter | `build/` |
| MkDocs | `site/` |

For a server-rendered app with no static output, start the dev or preview server and check URLs instead (`ogpreflight http://localhost:3000/ http://localhost:3000/blog/post`).

Run:

```bash
ogpreflight <build-folder> --format json --base-url <production URL if known>
```

Read `summary` and each page's `findings`. Each finding has a `rule`, a `severity` and a plain message.

## 3. Fix the source, never the build output

Edit the templates, layouts, page metadata or front matter that produce the HTML. Then rebuild and run the check again. Repeat until there are no errors and the warnings that remain are deliberate.

How to fix the common rules:

- `og-image-missing`: add a default share image in the base layout, and a per-page image where pages have their own cover. If the project has no image, make one: 1200x630 PNG or JPEG, under 300 KB, with the site name and page title in large text and safe margins of about 60 px. Put it in the static or public folder.
- `image-not-found`: the tag points to a path that is not in the build. Fix the path, or move the file into the folder the framework copies as is (`public/`, `static/`).
- `image-url-relative`: preview crawlers do not resolve relative URLs. Build the absolute URL from the site's configured base URL (for example `new URL(image, Astro.site)`, Next.js `metadataBase`, Hugo `absURL`, Jekyll `absolute_url`). Do not hard-code `localhost`.
- `image-unsupported-format`: SVG and AVIF are not shown. Export a PNG or JPEG next to the SVG and point the tag at it.
- `image-too-small`, `image-too-small-for-large-card`, `image-aspect-ratio`: use 1200x630. For `twitter:card` `summary`, use a square image of at least 400x400 instead.
- `image-file-too-large`, `image-file-heavy`: compress or resize to under 300 KB.
- `twitter-card-missing`: add `<meta name="twitter:card" content="summary_large_image">` to the base layout.
- `og-title-fallback`, `og-description-missing`: add `og:title` and `og:description` from the page's title and summary. Keep titles under 70 characters and descriptions under 200.
- `og-url-missing`, `og-url-relative`, `og-url-canonical-mismatch`: set `og:url` to the page's absolute canonical URL, the same one as `<link rel="canonical">`.
- `image-size-mismatch`: update or remove `og:image:width` and `og:image:height`.
- `image-alt-missing`: add `og:image:alt` describing the picture.

Framework notes:

- Next.js App Router: set `metadataBase` in the root layout and use the `openGraph` and `twitter` fields of `metadata` or `generateMetadata`. An `opengraph-image.png` file next to a page also works.
- Astro: put the tags in the shared layout's `<head>` and pass title, description and image as props.
- Hugo: use the built-in `opengraph.html` and `twitter_cards.html` internal templates, and set `images` in front matter.
- Jekyll: the `jekyll-seo-tag` plugin covers most tags; set `image` in front matter.

## 4. Report

Tell the user, in a few lines:

- how many pages were checked and how many errors and warnings are left,
- what you changed, by file,
- anything you could not fix (for example an image hosted elsewhere that needs `--fetch-remote`).

If they want to see the cards, run `ogpreflight <build-folder> --preview previews.html` and point them to the file.

Remind them that X, LinkedIn and Facebook cache cards. A page that was already shared may keep its old card for a while. Facebook's Sharing Debugger and LinkedIn's Post Inspector can refresh it; for X, sharing the URL with a harmless query string such as `?v=2` makes it fetch again.

## Optional: guard it in CI

If the project uses GitHub Actions and the user agrees, add a step after the build:

```yaml
- uses: nextammy/ogpreflight@v0.1.0
  with:
    path: dist
```
