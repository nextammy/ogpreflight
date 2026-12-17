from helpers import good_page
from ogpreflight.images import ImageInfo
from ogpreflight.parser import parse_html
from ogpreflight.rules import RULES, ResolvedImage, check_page


def local(url="https://example.com/og.png", fmt="png", w=1200, h=630, size=80_000, tag="og:image"):
    return ResolvedImage(url=url, source_tag=tag, kind="local", local_path="/x/og.png",
                         info=ImageInfo(fmt, w, h, size))


def rules_for(html, images):
    return {f.rule for f in check_page(parse_html(html), images)}


def test_good_page_is_clean():
    assert rules_for(good_page(), [local()]) == set()


def test_every_rule_has_a_known_severity():
    assert {r.severity for r in RULES.values()} <= {"error", "warning", "info"}
    assert len(RULES) == len({r.id for r in RULES.values()})


def test_bare_page():
    found = rules_for("<html><head></head></html>", [])
    assert {"og-title-missing", "og-image-missing", "og-description-missing",
            "twitter-card-missing", "og-url-missing", "og-type-missing"} <= found


def test_title_fallback_is_a_warning():
    html = "<html><head><title>Only a title</title></head></html>"
    findings = check_page(parse_html(html), [])
    by_rule = {f.rule: f for f in findings}
    assert by_rule["og-title-fallback"].severity == "warning"
    assert "og-title-missing" not in by_rule


def test_findings_are_sorted_worst_first():
    findings = check_page(parse_html("<html><head><title>t</title></head></html>"), [])
    order = [f.severity for f in findings]
    assert order == sorted(order, key=["error", "warning", "info"].index)


def test_relative_and_insecure_image_urls():
    assert "image-url-relative" in rules_for(good_page(image="/og.png"), [local(url="/og.png")])
    assert "image-url-relative" in rules_for(good_page(image="og.png"), [local(url="og.png")])
    assert "image-url-relative" in rules_for(good_page(image="//cdn.test/og.png"), [local(url="//cdn.test/og.png")])
    assert "image-url-insecure" in rules_for(good_page(image="http://example.com/og.png"),
                                             [local(url="http://example.com/og.png")])


def test_missing_image_file():
    image = ResolvedImage(url="https://example.com/og.png", source_tag="og:image", kind="local",
                          error="og:image points to og.png, which is not in the build output.")
    assert "image-not-found" in rules_for(good_page(), [image])


def test_unsupported_formats():
    for fmt in ("svg", "avif", "ico", "unknown"):
        assert "image-unsupported-format" in rules_for(good_page(), [local(fmt=fmt, w=None, h=None)])


def test_file_size_limits():
    assert "image-file-too-large" in rules_for(good_page(), [local(size=6 * 1024 * 1024)])
    found = rules_for(good_page(), [local(size=2 * 1024 * 1024)])
    assert "image-file-heavy" in found and "image-file-too-large" not in found


def test_dimension_limits():
    assert "image-too-small" in rules_for(good_page(), [local(w=150, h=150)])
    found = rules_for(good_page(), [local(w=280, h=210)])
    assert "image-too-small-for-large-card" in found
    assert "image-too-many-pixels" in rules_for(good_page(), [local(w=5000, h=2618)])


def test_aspect_ratio_depends_on_card_type():
    assert "image-aspect-ratio" in rules_for(good_page(), [local(w=1000, h=1000)])
    square_card = good_page().replace("summary_large_image", "summary")
    assert "image-aspect-ratio" not in rules_for(square_card, [local(w=1000, h=1000)])
    assert "image-aspect-ratio" in rules_for(square_card, [local(w=1200, h=630)])
    assert "image-aspect-ratio" not in rules_for(good_page(), [local(w=1200, h=675)])  # 16:9 is close enough


def test_declared_size_mismatch():
    html = good_page().replace("</head>", '<meta property="og:image:width" content="1200">'
                                          '<meta property="og:image:height" content="600"></head>')
    assert "image-size-mismatch" in rules_for(html, [local()])
    assert "image-size-mismatch" not in rules_for(html.replace('"600"', '"630"'), [local()])


def test_text_lengths():
    assert "title-too-long" in rules_for(good_page(title="x" * 71), [local()])
    long_desc = good_page().replace("A short description of the page.", "d" * 201)
    assert "description-too-long" in rules_for(long_desc, [local()])


def test_twitter_title_wins_for_length():
    html = good_page(title="x" * 90).replace("</head>", '<meta name="twitter:title" content="Short"></head>')
    assert "title-too-long" not in rules_for(html, [local()])


def test_invalid_and_missing_twitter_card():
    assert "twitter-card-invalid" in rules_for(good_page().replace("summary_large_image", "large"), [local()])
    no_card = good_page().replace('<meta name="twitter:card" content="summary_large_image">', "")
    assert "twitter-card-missing" in rules_for(no_card, [local()])


def test_og_url_checks():
    assert "og-url-relative" in rules_for(good_page().replace('content="https://example.com/"', 'content="/"'), [local()])
    mismatch = good_page().replace('href="https://example.com/"', 'href="https://example.com/other"')
    assert "og-url-canonical-mismatch" in rules_for(mismatch, [local()])
    trailing = good_page(path="/blog/").replace('href="https://example.com/blog/"',
                                                'href="https://EXAMPLE.com/blog/index.html"')
    assert "og-url-canonical-mismatch" not in rules_for(trailing, [local()])


def test_duplicates_and_empty_tags():
    dup = good_page().replace("</head>", '<meta property="og:title" content="Another"></head>')
    assert "duplicate-tag" in rules_for(dup, [local()])
    same = good_page().replace("</head>", '<meta property="og:title" content="Hello world"></head>')
    assert "duplicate-tag" not in rules_for(same, [local()])
    empty = good_page().replace("A short description of the page.", "")
    assert {"empty-content", "og-description-missing"} <= rules_for(empty, [local()])


def test_alt_text():
    no_alt = good_page().replace('<meta property="og:image:alt" content="A blue rectangle">', "")
    assert "image-alt-missing" in rules_for(no_alt, [local()])
    long_alt = good_page().replace("A blue rectangle", "a" * 421)
    assert "image-alt-too-long" in rules_for(long_alt, [local()])


def test_remote_image_not_checked_is_info():
    image = ResolvedImage(url="https://cdn.test/og.png", source_tag="og:image", kind="remote")
    findings = check_page(parse_html(good_page(image="https://cdn.test/og.png")), [image])
    assert [(f.rule, f.severity) for f in findings] == [("image-not-checked", "info")]
