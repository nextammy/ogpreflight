from ogpreflight.parser import parse_html


def test_reads_property_and_name_attributes():
    meta = parse_html("""
        <html><head>
        <meta property="og:title" content=" Hello &amp; welcome ">
        <meta name="og:description" content="Uses name= by mistake">
        <meta name="twitter:card" content="summary_large_image">
        <meta property="twitter:image" content="https://x.test/a.png">
        <meta name="description" content="ordinary description">
        </head></html>
    """)
    assert meta.first("og:title") == "Hello & welcome"
    assert meta.first("og:description") == "Uses name= by mistake"
    assert meta.first("twitter:card") == "summary_large_image"
    assert meta.first("twitter:image") == "https://x.test/a.png"
    assert not meta.has("description")
    assert meta.is_document


def test_keeps_repeated_tags_in_order():
    meta = parse_html('<head><meta property="og:image" content="a.png"><meta property="og:image" content="b.png"></head>')
    assert meta.tags["og:image"] == ["a.png", "b.png"]
    assert meta.count("og:image") == 2


def test_title_canonical_and_refresh():
    meta = parse_html("""<html><head><title>
        My   page </title>
        <link rel="alternate canonical" href="https://example.com/a">
        <meta http-equiv="Refresh" content="0; url=/b">
        </head><body><svg><title>icon</title></svg></body></html>""")
    assert meta.title == "My page"
    assert meta.canonical == "https://example.com/a"
    assert meta.refresh == "0; url=/b"


def test_svg_title_is_not_page_title():
    meta = parse_html("<html><body><svg><title>Logo</title></svg></body></html>")
    assert meta.title is None


def test_fragment_is_not_a_document():
    meta = parse_html("<div><p>Partial template</p></div>")
    assert not meta.is_document


def test_empty_content_is_kept_and_missing_content_ignored():
    meta = parse_html('<head><meta property="og:title" content=""><meta property="og:image"></head>')
    assert meta.tags["og:title"] == [""]
    assert not meta.has("og:image")
