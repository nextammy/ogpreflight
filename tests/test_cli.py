import functools
import http.server
import json
import threading

import pytest

from helpers import good_page, jpeg, png
from ogpreflight import cli
from ogpreflight.scanner import Options, scan


def make_site(root, pages, files=None):
    for rel, html in pages.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(html, encoding="utf-8")
    for rel, data in (files or {}).items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return root


def run_json(capsys, *args):
    code = cli.main(["--format", "json", *args])
    data = json.loads(capsys.readouterr().out)
    return code, {p["page"]: p for p in data["pages"]}, data["summary"]


def rule_ids(page):
    return {f["rule"] for f in page["findings"]}


def test_clean_site_exits_zero(tmp_path, capsys):
    make_site(tmp_path, {"index.html": good_page()}, {"og.png": png(1200, 630)})
    code, pages, summary = run_json(capsys, str(tmp_path))
    assert code == 0
    assert rule_ids(pages["index.html"]) == set()
    assert pages["index.html"]["images"][0]["width"] == 1200
    assert pages["index.html"]["images"][0]["kind"] == "local"
    assert summary["pages"] == 1 and summary["error"] == 0


def test_missing_image_fails(tmp_path, capsys):
    make_site(tmp_path, {"blog/post/index.html": good_page("/blog/post/", image="https://example.com/img/post.png")})
    code, pages, _ = run_json(capsys, str(tmp_path))
    assert code == 1
    assert "image-not-found" in rule_ids(pages["blog/post/index.html"])


def test_relative_image_is_error_but_file_is_still_checked(tmp_path, capsys):
    make_site(tmp_path, {"blog/a.html": good_page("/blog/a.html", image="cover.jpg")},
              {"blog/cover.jpg": jpeg(100, 100)})
    code, pages, _ = run_json(capsys, str(tmp_path))
    found = rule_ids(pages["blog/a.html"])
    assert code == 1
    assert {"image-url-relative", "image-too-small"} <= found


def test_base_url_with_path_prefix(tmp_path, capsys):
    page = good_page(image="https://user.github.io/project/assets/og.webp").replace(
        "https://example.com/", "https://user.github.io/project/")
    make_site(tmp_path, {"index.html": page}, {"assets/og.webp": png(1200, 630)})
    code, pages, _ = run_json(capsys, str(tmp_path), "--base-url", "https://user.github.io/project/")
    assert code == 0, pages
    assert pages["index.html"]["images"][0]["kind"] == "local"


def test_other_host_is_remote_and_not_fetched_by_default(tmp_path, capsys):
    make_site(tmp_path, {"index.html": good_page(image="https://cdn.example.net/og.png")})
    code, pages, _ = run_json(capsys, str(tmp_path))
    assert code == 0
    assert pages["index.html"]["images"][0]["kind"] == "remote"
    assert rule_ids(pages["index.html"]) == {"image-not-checked"}


def test_generated_image_endpoint_is_treated_as_remote(tmp_path, capsys):
    make_site(tmp_path, {"index.html": good_page(image="https://example.com/api/og?title=Hello")})
    code, pages, _ = run_json(capsys, str(tmp_path))
    assert code == 0
    assert pages["index.html"]["images"][0]["kind"] == "remote"


def test_image_outside_build_folder(tmp_path, capsys):
    make_site(tmp_path, {"index.html": good_page(image="/../../etc/passwd.png")})
    _, pages, _ = run_json(capsys, str(tmp_path))
    assert any("outside the build folder" in f["message"] for f in pages["index.html"]["findings"])


def test_twitter_image_is_checked_separately(tmp_path, capsys):
    page = good_page().replace("</head>", '<meta name="twitter:image" content="https://example.com/tw.png"></head>')
    make_site(tmp_path, {"index.html": page}, {"og.png": png(1200, 630)})
    code, pages, _ = run_json(capsys, str(tmp_path))
    assert code == 1
    assert [i["tag"] for i in pages["index.html"]["images"]] == ["og:image", "twitter:image"]
    assert any("twitter:image points to tw.png" in f["message"] for f in pages["index.html"]["findings"])


def test_skips_redirects_fragments_and_404(tmp_path, capsys):
    make_site(tmp_path, {
        "index.html": good_page(),
        "old.html": '<html><head><meta http-equiv="refresh" content="0;url=/"></head></html>',
        "partials/nav.html": "<nav>menu</nav>",
        "404.html": "<html><head><title>Not found</title></head></html>",
        "node_modules/pkg/readme.html": "<html><head></head></html>",
        "notes.txt": "not html",
    }, {"og.png": png(1200, 630)})
    code, pages, summary = run_json(capsys, str(tmp_path))
    assert code == 0
    assert set(pages) == {"index.html", "old.html", "partials/nav.html"}
    assert pages["old.html"]["skipped"] == "redirect page"
    assert summary["pages"] == 1 and summary["skipped"] == 2

    code, pages, _ = run_json(capsys, str(tmp_path), "--no-default-excludes", "--exclude", "partials/*")
    assert "404.html" in pages and "partials/nav.html" not in pages
    assert code == 1  # 404 page has no og:image


def test_strict_and_ignore(tmp_path, capsys):
    page = good_page().replace('<meta property="og:url" content="https://example.com/">', "")
    make_site(tmp_path, {"index.html": page}, {"og.png": png(1200, 630)})
    assert run_json(capsys, str(tmp_path))[0] == 0
    assert run_json(capsys, str(tmp_path), "--strict")[0] == 1
    code, pages, _ = run_json(capsys, str(tmp_path), "--strict", "--ignore", "og-url-missing,og-type-missing")
    assert code == 0
    assert rule_ids(pages["index.html"]) == set()


def test_unknown_rule_is_usage_error(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["--ignore", "no-such-rule", "."])
    assert exc.value.code == 2


def test_bad_base_url_is_usage_error(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["--base-url", "example.com", "."])
    assert exc.value.code == 2


def test_nothing_to_check(tmp_path, capsys):
    assert cli.main([str(tmp_path / "missing")]) == 1
    captured = capsys.readouterr()
    assert "no such file or folder" in captured.out
    assert "No pages were checked" in captured.err


def test_single_file_target(tmp_path, capsys):
    make_site(tmp_path, {"page.html": good_page(image="/og.png")}, {"og.png": png(1200, 630)})
    code, pages, _ = run_json(capsys, str(tmp_path / "page.html"))
    assert rule_ids(pages["page.html"]) == {"image-url-relative"}


def test_text_output(tmp_path, capsys):
    make_site(tmp_path, {"index.html": "<html><head><title>Hi</title></head></html>"})
    code = cli.main([str(tmp_path), "--color", "never"])
    out = capsys.readouterr().out
    assert code == 1
    assert "index.html" in out and "og-image-missing" in out
    assert "og-type-missing" not in out  # info hidden without -v
    assert out.strip().endswith("across 1 page.")
    cli.main([str(tmp_path), "--color", "never", "-v"])
    assert "og-type-missing" in capsys.readouterr().out


def test_github_output_and_step_summary(tmp_path, capsys, monkeypatch):
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    site = make_site(tmp_path / "site", {"a,b.html": "<html><head><title>x</title></head></html>"})
    code = cli.main([str(site), "--format", "github"])
    out = capsys.readouterr().out
    assert code == 1
    assert "::error file=" in out and "a%2Cb.html" in out and "title=ogpreflight og-image-missing::" in out
    assert "| `a,b.html` | error | `og-image-missing` |" in summary.read_text()


def test_preview_report(tmp_path, capsys):
    # The page itself escapes the title correctly; the report must too.
    page = good_page(title="Tom &amp; &quot;Jerry&quot; &lt;script&gt;alert(1)&lt;/script&gt;")
    site = make_site(tmp_path / "site", {"index.html": page}, {"og.png": png(1200, 630)})
    report = tmp_path / "report.html"
    cli.main([str(site), "--preview", str(report)])
    doc = report.read_text()
    assert "site/og.png" in doc
    assert "<script>alert(1)</script>" not in doc
    assert "Tom &amp; &quot;Jerry&quot; &lt;script&gt;" in doc
    assert "Preview written to" in capsys.readouterr().out


def test_list_rules(capsys):
    assert cli.main(["--list-rules"]) == 0
    assert "image-not-found" in capsys.readouterr().out


# Live URLs, against a local server


@pytest.fixture
def server(tmp_path, monkeypatch):
    for var in ("http_proxy", "HTTP_PROXY", "https_proxy", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(tmp_path))
    handler.log_message = lambda *a, **k: None
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield tmp_path, f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


def test_live_url(server, capsys):
    root, base = server
    make_site(root, {"index.html": good_page(image="/og.png"), "broken.html": good_page(image="/nope.png")},
              {"og.png": png(1200, 630)})
    results = scan([f"{base}/index.html", f"{base}/broken.html", f"{base}/missing.html"], Options())
    ok, broken, missing = results
    assert ok.images[0].info.width == 1200
    assert {f.rule for f in ok.findings} == {"image-url-relative"}
    assert "image-not-found" in {f.rule for f in broken.findings}
    assert "HTTP 404" in broken.images[0].error
    assert missing.skipped == "could not load page (HTTP 404)"


def test_fetch_remote_for_local_build(server, tmp_path, capsys):
    root, base = server
    make_site(root, {}, {"cdn/og.png": png(1200, 630)})
    site = make_site(tmp_path / "build", {"index.html": good_page(image=f"{base}/cdn/og.png")})
    code, pages, _ = run_json(capsys, str(site), "--fetch-remote", "--ignore", "image-url-insecure")
    assert code == 0
    image = pages["index.html"]["images"][0]
    assert (image["kind"], image["width"], image["height"]) == ("remote", 1200, 630)
