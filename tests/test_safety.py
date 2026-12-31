"""Hostile pages, fact files, lists and drafts. Nothing here goes online."""

import gzip
import io
import ipaddress
import json
import sys
import time

import httpx
import pytest

from ai_search_schema_markup_checker import cli, fetch, robots, safety
from ai_search_schema_markup_checker.fetch import HttpFetcher

FACTS = """site: "https://example.com"
organization:
  id: "https://example.com/#organization"
  name: "Example Pumps"
  home_url: "/"
  source: "owner"
  status: confirmed
  description: "Example Pumps repairs pumps."
"""


def fetcher(answer, **options):
    seen = []

    def handle(request):
        seen.append(str(request.url))
        return answer(request)
    return HttpFetcher(transport=httpx.MockTransport(handle), **options), seen


def labels(**extra):
    org = {"@context": "https://schema.org", "@type": "Organization", "name": "Example Pumps", "url": "https://example.com/", **extra}
    return f'<html><script type="application/ld+json">{json.dumps(org)}</script><body>Example Pumps</body></html>'


# What a page can make the tool open

@pytest.mark.parametrize("url", ["http://127.0.0.1/", "http://localhost:3000/", "http://10.0.0.1/", "http://192.168.1.1/admin",
                                 "http://169.254.169.254/latest/meta-data/", "http://[::1]/", "http://[::ffff:127.0.0.1]/", "http://0.0.0.0/",
                                 "http://2130706433/", "http://100.64.0.1/", "http://0x7f000001/", "http://127.1/",
                                 "http://0177.0.0.1/"])
def test_addresses_on_the_users_own_network_are_private(url):
    assert safety.private_address(url)


def test_an_address_written_as_plain_numbers_is_read_the_same_on_every_computer():
    """Mac and Linux open 2130706433 as 127.0.0.1 and Windows may not, so the tool reads these forms itself."""
    read = safety._numeric_ipv4
    for text in ["2130706433", "0x7f000001", "127.1", "0177.0.0.1", "127.0.0.1", "127.0.0.1."]:
        assert read(text) == ipaddress.IPv4Address("127.0.0.1"), text
    assert read("134744072") == ipaddress.IPv4Address("8.8.8.8")
    for text in ["example.com", "1.2.3.4.5", "256.1.1.1", "08", "4294967296", "12ab", "", "1..2", "٣"]:
        assert read(text) is None, text


def test_output_is_utf8_where_the_system_would_refuse_a_character(tmp_path, monkeypatch):
    """Before Python 3.15, Windows gives saved output an old encoding. A page in another script must not end the run."""
    page = tmp_path / "page.html"
    page.write_text('<html><head><title>東京 → ✓</title><script type="application/ld+json">'
                    '{"@context": "https://schema.org", "@type": "Organization", "name": "東京 → ✓"}</script></head>'
                    "<body><h1>東京 → ✓</h1></body></html>", encoding="utf-8")
    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding="cp1252"))
    monkeypatch.delenv("PYTHONIOENCODING", raising=False)
    cli.main(["check", "--html-file", str(page), "--verbose", "--no-lookups"])
    sys.stdout.flush()
    assert "東京" in raw.getvalue().decode("utf-8")


def test_a_public_address_is_not_private():
    assert not safety.private_address("http://93.184.215.14/")


def test_a_redirect_to_the_users_own_network_is_not_followed():
    page, seen = fetcher(lambda r: httpx.Response(302, headers={"location": "http://192.168.1.1/admin"}),
                         own="https://example.com", is_private=safety.private_address)
    assert "own computer" not in page.get("https://example.com/").error
    assert "not opened" in page.get("https://example.com/").error and seen == ["https://example.com/"]


def test_the_site_the_user_named_may_be_on_their_own_computer():
    page, _ = fetcher(lambda r: httpx.Response(200, text="hello"), own="http://localhost:3000/", is_private=safety.private_address)
    assert page.get("http://localhost:3000/").ok
    assert not page.get("http://127.0.0.1:8080/").ok


def test_redirects_still_work_and_stop():
    page, _ = fetcher(lambda r: httpx.Response(301, headers={"location": "/new"}) if r.url.path == "/" else httpx.Response(200, text="é"))
    found = page.get("https://example.com/")
    assert (found.url, found.status, found.text) == ("https://example.com/new", 200, "é")
    loop, seen = fetcher(lambda r: httpx.Response(302, headers={"location": "/again"}))
    assert "redirects" in loop.get("https://example.com/").error and len(seen) == fetch.MAX_REDIRECTS + 1


def test_one_page_cannot_flood_another_site(schema):
    links = [f"https://victim.example/{n}" for n in range(500)]

    def site(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="".join(f"Sitemap: https://victim.example/s{n}\n" for n in range(500)))
        return httpx.Response(200, html=labels(sameAs=links))
    page, seen = fetcher(site)
    result = cli.check("https://example.com/", page, schema)
    assert sum("victim" in url for url in seen) <= 25
    assert "Only the first 20 links were opened" in json.dumps([f.message for c in result.checks for f in c.findings])


# Pages made to use up the computer

def test_a_packed_page_cannot_fill_the_memory():
    packed = gzip.compress(b"\0" * 60_000_000)
    page, _ = fetcher(lambda r: httpx.Response(200, headers={"content-encoding": "gzip", "content-type": "text/html"}, content=packed))
    assert "larger than" in page.get("https://example.com/").error
    twice, _ = fetcher(lambda r: httpx.Response(200, headers={"content-encoding": "gzip, gzip"}, content=gzip.compress(packed)))
    assert "packed more than once" in twice.get("https://example.com/").error


def test_a_page_that_never_ends_is_given_up(monkeypatch):
    clock = iter(range(0, 100_000, 30))
    monkeypatch.setattr(fetch.time, "monotonic", lambda: next(clock))

    def drip():
        while True:
            yield b"a"
    page, _ = fetcher(lambda r: httpx.Response(200, content=drip()))
    assert "still loading" in page.get("https://example.com/").error


def test_a_hostile_robots_pattern_is_quick():
    start = time.monotonic()
    assert not robots.Rule(False, "/" + "*a" * 40 + "*b").matches("/" + "a" * 3000)
    assert time.monotonic() - start < 1


@pytest.mark.parametrize("pattern, path, expected", [
    ("/a*b", "/axxb/c", True), ("/a*b$", "/axxb/c", False), ("/a*b$", "/abxb", True), ("/a$", "/a", True), ("/a$", "/ab", False),
    ("*", "/x", True), ("/a*$", "/abc", True), ("/ab*b$", "/ab", False), ("/*.php$", "/x.php", True), ("", "/x", False), ("$", "/", False),
])
def test_robots_patterns_mean_the_same_as_before(pattern, path, expected):
    assert robots.Rule(False, pattern).matches(path) is expected


def test_deep_labels_and_files_end_in_a_message(tmp_path, schema, capsys):
    page, _ = fetcher(lambda r: httpx.Response(200, html='<script type="application/ld+json">' + "[" * 100_000 + "</script>"))
    cli.check("https://example.com/", page, schema)
    (tmp_path / "facts.yaml").write_text("a: " + "[" * 5000 + "]" * 5000, encoding="utf-8")
    assert cli.main(["build", "--facts", str(tmp_path / "facts.yaml"), "--page", "/", "--out", str(tmp_path / "o")]) == 2
    assert "nested too deeply" in capsys.readouterr().err


# What reaches the screen

def test_a_page_cannot_send_commands_to_the_terminal(tmp_path, capsys):
    saved = tmp_path / "page.html"
    saved.write_text(labels(name="Acme\x1b[2J\x1b]0;x\x07\u202e", sameAs=["x\x1b[2J"]), encoding="utf-8")
    for style in ("text", "markdown", "json"):
        cli.main(["check", "--html-file", str(saved), "--format", style, "--verbose"])
        said = capsys.readouterr()
        assert not safety.CONTROL.search(said.out + said.err)


# Fact files and page lists

def build(tmp_path, facts):
    (tmp_path / "facts.yaml").write_text(facts, encoding="utf-8")
    return cli.main(["build", "--facts", str(tmp_path / "facts.yaml"), "--page", "/", "--out", str(tmp_path / "out")])


@pytest.mark.parametrize("bad", ["Pumps </script><script>alert(1)</script>", "<img src=x onerror=alert(1)>", "[us](javascript:alert(1))",
                                 "&lt;script&gt;alert(1)&lt;/script&gt;", "java\\tscript:alert(1)", "Pumps \\e[2J"])
def test_code_in_a_fact_is_refused(tmp_path, capsys, bad):
    assert build(tmp_path, FACTS.replace("Example Pumps repairs pumps.", bad)) == 2
    assert "plain text" in capsys.readouterr().err and not (tmp_path / "out").exists()


@pytest.mark.parametrize("good", ["Pumps under 5 psi, flow < 10 gpm & > 2", "Fish & Chips", "A <3 for pumps"])
def test_ordinary_signs_in_a_fact_are_fine(good):
    assert safety.unsafe_fact({"description": good}) == ""


def test_a_file_that_unfolds_forever_is_refused(tmp_path, capsys):
    bomb = "a0: &a0 [x,x,x,x,x,x,x,x,x]\n" + "".join(f"a{n}: &a{n} [{','.join([f'*a{n - 1}'] * 9)}]\n" for n in range(1, 10))
    assert build(tmp_path, bomb + FACTS) == 2
    assert "shortcuts" in capsys.readouterr().err


def test_code_in_a_page_list_is_refused(tmp_path):
    from ai_search_schema_markup_checker.csv_reader import ListError, read_pages
    (tmp_path / "u.csv").write_text("url,keyword\n/a,<script>alert(1)</script>\n", encoding="utf-8")
    with pytest.raises(ListError, match="plain text"):
        read_pages(tmp_path / "u.csv")


# Drafts

def draft(tmp_path, capsys, change=None, **files):
    assert build(tmp_path, FACTS) == 0
    out = tmp_path / "out"
    if change:
        data = json.loads((out / "snippet.jsonld").read_text(encoding="utf-8"))
        change(data)
        (out / "snippet.jsonld").write_text(json.dumps(data), encoding="utf-8")
        (out / "snippet.html").write_text(f'<script type="application/ld+json">{json.dumps(data)}</script>', encoding="utf-8")
    for name, extra in files.items():
        path = out / name.replace("_", ".")
        path.write_text(path.read_text(encoding="utf-8") + extra, encoding="utf-8")
    capsys.readouterr()
    code = cli.main(["check-draft", "--dir", str(out), "--facts", str(tmp_path / "facts.yaml")])
    said = capsys.readouterr()
    return code, said.out + said.err


@pytest.mark.parametrize("extra", ["<script src=https://evil.example/x.js></script>", "<iframe src=x>", "hello"])
def test_nothing_may_be_added_to_the_file_people_paste(tmp_path, capsys, extra):
    code, said = draft(tmp_path, capsys, snippet_html=extra)
    assert code == 1 and "nothing else" in said


@pytest.mark.parametrize("extra", [
    "<script>alert(1)</script>", "<img src=x onerror=alert(1)>", "<iframe src=https://evil.example></iframe>", "<!--><script>alert(1)</script>-->",
    "<h2 onclick=alert(1)>Hi</h2>", '<a href="javascript:alert(1)">x</a>', "[x](javascript:alert(1))", "[x](java&#115;cript:alert(1))",
    "<svg/onload=alert(1)>", '<p style="display:none">x</p>',
])
def test_code_in_the_visible_text_is_refused(tmp_path, capsys, extra):
    code, said = draft(tmp_path, capsys, visible_md=extra)
    assert code == 1 and "could run code" in said


def test_simple_formatting_in_the_visible_text_is_fine():
    assert safety.unsafe_copy('<h2>Hi</h2>\n<p>Call <a href="tel:+15550100">us</a><br/></p> <!-- note --> 2 < 3 [a](/b)') == []


@pytest.mark.parametrize("change, says", [
    (lambda d: d.update({"@context": {"@vocab": "https://evil.example/"}}), "@context must be"),
    (lambda d: d["@graph"][0].update({"@context": {"name": "https://evil.example/"}}), "@context must be"),
    (lambda d: d["@graph"].append({"@type": "WebPage", "@id": "https://evil.example/#p"}), "own site"),
    (lambda d: d["@graph"].append({"@type": "WebPage", "@id": "https://example.com/</script><script>alert(1)</script>"}), "nothing else"),
    (lambda d: d["@graph"].append({"@type": "BreadcrumbList", "description": "Best in town"}), "breadcrumb can't hold"),
])
def test_tricks_in_the_markup_are_refused(tmp_path, capsys, change, says):
    code, said = draft(tmp_path, capsys, change)
    assert code == 1 and says in said


def test_a_breadcrumb_name_nobody_checked_is_shown_to_a_person(tmp_path, capsys):
    crumbs = {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "Award winner", "item": "https://example.com/a/"}]}
    code, said = draft(tmp_path, capsys, lambda d: d["@graph"].append(crumbs))
    assert code == 0 and "Breadcrumb: Award winner" in said


# Spending

@pytest.mark.parametrize("extra, code", [([], 2), (["--max-calls", "100"], 2)])
def test_a_large_paid_run_needs_the_limit_typed_out(tmp_path, capsys, monkeypatch, extra, code):
    monkeypatch.setattr(httpx, "Client", lambda **k: pytest.fail("a call was about to be made"))
    prompt = "{{id: {0}, kind: named, role: {0}, text: q, expected_facts: [x], expected_sources: [y]}}"
    (tmp_path / "p.yaml").write_text("providers: [openai]\nruns_per_prompt: 5000\nmax_calls: 99999999\nprompts:\n- "
                                     + prompt.format("test") + "\n- " + prompt.format("control") + "\n", encoding="utf-8")
    assert cli.main(["test", "--config", str(tmp_path / "p.yaml"), "--label", "baseline-1", "--yes", *extra]) == code
    said = capsys.readouterr().err
    assert "--max-calls" in said and "No calls made" in said
