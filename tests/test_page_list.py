"""`proof check --urls`: a chosen list of made-up pages, served by a mock. Nothing here goes online."""

import json
import time
from functools import partial

import httpx
import pytest

from conftest import FIXTURES
from ai_search_schema_markup_checker import cli, csv_reader, page_list, vocab
from ai_search_schema_markup_checker.csv_reader import ListError, Row, read_pages
from ai_search_schema_markup_checker.fetch import HttpFetcher
from ai_search_schema_markup_checker.report import PROMISE

SITE = "https://fernquill-roofing.example"
ORG = {"@type": "RoofingContractor", "@id": f"{SITE}/#organization", "name": "Fernquill Roofing", "url": f"{SITE}/",
       "telephone": "+1-503-555-0148", "sameAs": ["https://profiles.example/fernquill"]}
GOOD = "Fernquill Roofing. Call (503) 555-0148."
NOT_THEM = " Fernquill Roofing is not affiliated with Fernquill Roof Supply."


def page(body=GOOD, **changes):
    org = {**ORG, "disambiguatingDescription": NOT_THEM.strip(), **changes}
    label = json.dumps({"@context": "https://schema.org", **{k: v for k, v in org.items() if v is not None}})
    return f'<html><head><script type="application/ld+json">{label}</script></head><body><p>{body}{NOT_THEM}</p></body></html>'


class Site:
    """A made-up website. A page is HTML, a status number, an exception, or a ready-made response."""

    def __init__(self, pages):
        self.pages = {"/robots.txt": "User-agent: *\nAllow: /\n", "/sitemap.xml": f"<urlset><loc>{SITE}/secret/</loc></urlset>", **pages}
        self.requests, self.waits = [], []

    def __call__(self, request):
        path = request.url.path
        self.requests.append(path if request.url.host == "fernquill-roofing.example" else str(request.url))
        if request.url.host != "fernquill-roofing.example":
            return httpx.Response(200, html="<p>profile</p>")
        found = self.pages.get(path, 404)
        if isinstance(found, list):  # one answer after another; the last one stays
            found = found.pop(0) if len(found) > 1 else found[0]
        if isinstance(found, BaseException):
            raise found
        if isinstance(found, httpx.Response):
            return found
        return httpx.Response(found, html="") if isinstance(found, int) else httpx.Response(200, html=found)


@pytest.fixture
def serve(monkeypatch, tmp_path):
    """Run the command on a made-up site inside an empty folder, without really waiting."""
    monkeypatch.chdir(tmp_path)

    def start(pages, rows=None):
        site = Site(pages)
        monkeypatch.setattr(cli, "HttpFetcher", partial(HttpFetcher, transport=httpx.MockTransport(site)))
        monkeypatch.setattr(page_list.time, "sleep", site.waits.append)
        listed = rows or [p for p in pages if not p.endswith((".txt", ".xml"))]
        (tmp_path / "pages.csv").write_text("url,parent_url,page_type,keyword\n" + "".join(f"{p},,,\n" for p in listed))
        return site
    return start


def go(*extra, site=SITE):
    return cli.main(["check", "--urls", "pages.csv", "--vocab", str(vocab.bundled_path()), *(["--site", site] if site else []), *extra])


def part(text, start, end="\n\n"):
    return text.split(start, 1)[1].split(end, 1)[0]


# --- reading the list ---

def listed(tmp_path, content):
    target = tmp_path / "list.csv"
    target.write_bytes(content if isinstance(content, bytes) else content.encode())
    return read_pages(target)


def test_the_example_list_is_read():
    rows = read_pages(FIXTURES.parents[1] / "examples" / "urls.example.csv")
    assert len(rows) == 8 and rows[5] == Row(7, "/locations/northtown/", "/locations/", "location", "pump repair northtown")


@pytest.mark.parametrize("content", [
    "url\n/a/\n", "\ufeffURL , Keyword\n/a/,\"roofs, gutters\"\n", "url;keyword\r\n/a/;x\r\n\r\n;\r\n", "keyword\turl\nx\t/a/\n",
    "url,keyword\n/a/,x\n".encode("utf-16"), "url,keyword\n/a/,café\n".encode("cp1252"), "url,keyword\n/a/,x,,\n", '"url"\n"/a/"\n',
])
def test_ways_a_spreadsheet_saves_a_list(tmp_path, content):
    assert [r.url for r in listed(tmp_path, content)] == ["/a/"]


@pytest.mark.parametrize("content, says", [
    ("/a/\n/b/\n", "first line with column names, including: url"), ("", "column names"), ("url\n", "no pages"),
    ("url,keyword\n/a/,roofs, gutters\n", 'Line 2 has more values'), ("url,keyword\n/a/,x\n,y\n", "Line 3 has no url"), (b"PK\x03\x04zip", "Excel"),
])
def test_a_list_that_cant_be_read_says_why(tmp_path, content, says):
    with pytest.raises(ListError, match=says):
        listed(tmp_path, content)


def test_step_10_can_ask_for_every_column(tmp_path):
    (tmp_path / "list.csv").write_text("url,keyword\n/a/,x\n")
    with pytest.raises(ListError, match="including: parent_url, page_type"):
        read_pages(tmp_path / "list.csv", required=csv_reader.COLUMNS)


# --- choosing the pages ---

def rows(*urls):
    return [Row(n, url) for n, url in enumerate(urls, start=2)]


@pytest.mark.parametrize("section", ["/locations/", "/locations", "locations", f"{SITE}/locations/"])
def test_a_section_matches_whole_path_parts(section):
    chosen = page_list.plan(rows("/", "/locations/", "/locations", "/locations/north/", "/locations-old/", "/old/locations/", "/Locations/x", "/locations?p=2"),
                            SITE, section)
    assert [u.removeprefix(SITE) for u in chosen.urls] == ["/locations/", "/locations", "/locations/north/", "/locations?p=2"]


def test_repeats_are_skipped_with_a_note():
    chosen = page_list.plan(rows(f"{SITE}/a/", f"{SITE}/a/#top", "http://www.fernquill-roofing.example/a/", f"{SITE}/a/?b=1"))
    assert chosen.urls == [f"{SITE}/a/", f"{SITE}/a/?b=1"]
    assert chosen.notes == ["Line 3 repeats /a/, so it was skipped.", "Line 4 repeats /a/, so it was skipped."]


@pytest.mark.parametrize("urls, site, section, says", [
    (["/a/"], "", "", "--site"),
    ([f"{SITE}/a/", "https://other.example/", f"{SITE}/b/"], "", "", r"mixes websites: fernquill-roofing.example \(2 pages, first on line 2\); other.example \(1 page, first on line 3\)"),
    ([f"{SITE}/a/", "https://blog.fernquill-roofing.example/"], "", "", "mixes websites"),
    ([f"{SITE}/a/", "https://other.example/x/"], "", "/a/", "mixes websites"),
    ([f"{SITE}/a/"], "https://other.example", "", "not on other.example"),
    (["about/"], SITE, "", 'Line 2: "about/"'), (["//cdn.example/x"], SITE, "", "Line 2"), (["mailto:a@b.example"], SITE, "", "Line 2"),
    (["https://[bad/"], SITE, "", "Line 2"), (["/a/"], "ftp://x", "", "isn't a website address"),
    (["/a/"], SITE, "/b/", "No page in the list is under /b/"),
])
def test_a_list_that_cant_be_used_says_why(urls, site, section, says):
    with pytest.raises(ListError, match=says):
        page_list.plan(rows(*urls), site, section)


def test_a_refused_list_sends_nothing_and_makes_no_folder(serve, capsys, tmp_path):
    site = serve({"/a/": page()}, rows=[f"{SITE}/a/", "https://other.example/"])
    assert go(site=None) == 2
    assert "mixes websites" in capsys.readouterr().err
    assert site.requests == [] and not (tmp_path / "check-reports").exists()


# --- the run ---

def test_only_listed_pages_are_opened_and_shared_files_once(serve, capsys):
    link = GOOD + ' <a href="/linked/">more</a>'
    site = serve({"/": page(link), "/a/": page(link), "/b/": page(link), "/other/": page()}, rows=["/", "/a/", "/b/"])
    assert go() == 0
    assert sorted(site.requests) == sorted(["/", "/a/", "/b/", "/robots.txt", "/sitemap.xml", "/llms.txt", "https://profiles.example/fernquill"])
    assert len(site.waits) == len(site.requests) - 1 and all(0.5 < w <= page_list.PAUSE for w in site.waits)
    out = capsys.readouterr()
    assert out.err.startswith("Checking 3 pages on fernquill-roofing.example, one at a time with a 1-second pause.")
    assert "3 checked, 0 not checked" in out.out


def test_the_summary_ranks_counts_and_lists_what_was_missed(serve, capsys, tmp_path):
    away = httpx.Response(301, headers={"location": "https://elsewhere.example/"})
    moved = httpx.Response(301, headers={"location": "/one/"})
    serve({"/clean/": page(), "/one/": page("Fernquill Roofing."), "/three/": page("Fernquill Roofing.", sameAs=None, email="a@b.example"),
           "/gone/": 404, "/shut/": 403, "/away/": away, "/moved/": moved, "/slow/": httpx.ReadTimeout("too slow"),
           "/file/": httpx.Response(200, content=b"%PDF", headers={"content-type": "application/pdf"})})
    assert go() == 1
    text = capsys.readouterr().out
    assert text.strip().splitlines()[1] == PROMISE and "/10" not in text
    ranked = [line.split() for line in part(text, "FIRST\n").splitlines()[1:]]
    assert [(r[0], r[3]) for r in ranked] == [("3", "/three/"), ("1", "/one/"), ("0", "/clean/")]
    repeats = part(text, "ACROSS PAGES\n")
    assert "2 of 3 pages, error: Every fact in the labels is also on the visible page" in repeats
    assert '- 2 of 3: The labels say the phone number' in repeats and "sameAs" not in repeats
    missed = part(text, "NOT CHECKED\n")
    for path, reason in {"/gone/": "HTTP 404", "/shut/": "refused this tool (HTTP 403)", "/away/": "another website (elsewhere.example)",
                         "/slow/": "didn't answer", "/file/": "application/pdf"}.items():
        assert any(line.startswith(f"  {path}: ") and reason in line for line in missed.splitlines())
    assert "/moved/ was skipped, because it opens the same page as /one/." in text and "1 the same as another page" in text
    folder = next((tmp_path / "check-reports").iterdir())
    assert "Level:" in (folder / "003-three.txt").read_text() and PROMISE in (folder / "003-three.txt").read_text()
    assert (folder / "summary.txt").read_text().strip() == text.split("\n\nThis summary, in full")[0].strip()


def test_one_strange_page_doesnt_end_the_run(serve, capsys, monkeypatch):
    serve({"/a/": page(), "/odd/": page(), "/surrogate/": page(alternateName="\ud800 Fernquill"), "/b/": page()})
    real = cli.check
    monkeypatch.setattr(cli, "check", lambda url, *a, **k: 1 / 0 if "/odd/" in url else real(url, *a, **k))
    go()
    text = capsys.readouterr().out
    assert "3 checked, 1 not checked" in text and "/odd/: this tool failed on it (ZeroDivisionError" in text


def test_broken_characters_shared_by_two_pages_can_be_printed(serve, capsys):
    serve({"/a/": page(alternateName="\ud800 Roofs"), "/b/": page(alternateName="\ud800 Roofs")})
    assert go() == 1
    assert '2 of 2: The labels say the other name (alternateName) of Fernquill Roofing is "? Roofs"' in capsys.readouterr().out


def test_a_long_run_doesnt_hold_every_page_in_memory(serve, monkeypatch):
    serve({"/a/": page(), "/b/": page()})
    made, start = [], cli.HttpFetcher
    monkeypatch.setattr(cli, "HttpFetcher", lambda **k: made.append(start(**k)) or made[0])
    go()
    assert made[0]._cache == {}


@pytest.mark.parametrize("trouble", [403, 429, 503, httpx.ConnectError("no answer")])
def test_the_run_stops_when_the_site_keeps_refusing(serve, capsys, trouble):
    site = serve({"/a/": page(), **{f"/{n}/": trouble for n in range(8)}})
    assert go() == (2 if trouble in (403, 429) else 1)
    text = capsys.readouterr().out
    assert [r for r in site.requests if r in {f"/{n}/" for n in range(8)}] == ["/0/", "/1/", "/2/"]
    assert "STOPPED EARLY" in text and "1 checked, 8 not checked" in text
    assert text.count("not tried, because the run stopped early") == 5


def test_refusals_that_arent_in_a_row_dont_stop_the_run(serve, capsys):
    serve({"/1/": 403, "/2/": 403, "/3/": page(), "/4/": 403, "/5/": 403, "/6/": 404, "/7/": 404, "/8/": 404, "/9/": page()})
    go()
    text = capsys.readouterr().out
    assert "STOPPED" not in text and "2 checked, 7 not checked" in text


def test_stopping_by_hand_keeps_what_is_done(serve, capsys):
    serve({"/a/": page(), "/b/": KeyboardInterrupt(), "/c/": page()})
    assert go() == 2
    text = capsys.readouterr().out
    assert "You stopped the run" in text and "1 checked, 2 not checked" in text


def test_nothing_is_overwritten(serve, capsys, tmp_path):
    serve({"/a/": page()})
    assert go() == go() == 0
    assert len(list((tmp_path / "check-reports").iterdir())) == 2
    assert go("-o", "mine", "--format", "json") == 0
    before = (tmp_path / "mine" / "001-a.json").read_text()
    assert json.loads(before)["errors"] == 0
    assert go("-o", "mine") == 2
    assert "never overwritten" in capsys.readouterr().err and (tmp_path / "mine" / "001-a.json").read_text() == before


def test_a_long_list_is_shortened_on_screen_only(serve, capsys, tmp_path):
    serve({f"/{n}/": page() for n in range(25)})
    go("-o", "out")
    assert "... and 5 more pages, listed in summary.txt" in capsys.readouterr().out
    assert "024-23" in (tmp_path / "out" / "summary.txt").read_text() and "more pages" not in (tmp_path / "out" / "summary.txt").read_text()


def test_600_pages(serve, capsys, tmp_path):
    filler = "<p>We repair and replace roofs on homes and small shops near the coast.</p>" * 200
    site = serve({f"/locations/town-{n}/": page((GOOD if n % 3 else "Fernquill Roofing.") + filler) for n in range(600)})
    start = time.monotonic()
    assert go("--section", "/locations/") == 1
    seconds = time.monotonic() - start
    text = capsys.readouterr().out
    assert "600 checked" in text and "200 of 600 pages, error" in text
    assert len(site.requests) == 604 and site.requests.count("/robots.txt") == site.requests.count("/sitemap.xml") == 1
    assert len(list(next((tmp_path / "check-reports").iterdir()).iterdir())) == 601
    print(f"600 mocked pages took {seconds:.1f} seconds")
    assert seconds < 120


# --- robots.txt gets a second try ---

@pytest.mark.parametrize("trouble", [503, httpx.ConnectError("no answer")])
def test_robots_that_works_the_second_time_is_no_error(serve, capsys, trouble):
    site = serve({"/a/": page(), "/b/": page(), "/robots.txt": [trouble, "User-agent: *\nAllow: /\n"]})
    assert go() == 0
    assert site.requests.count("/robots.txt") == 2
    assert "WHOLE SITE" not in capsys.readouterr().out


def test_robots_that_fails_twice_is_said_once(serve, capsys, tmp_path):
    site = serve({"/a/": page(), "/b/": page("Fernquill Roofing."), "/c/": page(), "/robots.txt": 503})
    assert go("-o", "out") == 1
    text = capsys.readouterr().out
    assert site.requests.count("/robots.txt") == 2
    assert text.count("robots.txt couldn't be read (HTTP 503, tried twice)") == 1
    assert [line.split()[0] for line in part(text, "FIRST\n").splitlines()[1:]] == ["1", "0", "0"]
    assert part(text, "ACROSS PAGES\n").strip() == "None."
    assert "tried twice" in (tmp_path / "out" / "001-a.txt").read_text()


@pytest.mark.parametrize("answer", [403, 404, httpx.Response(503, headers={"cf-mitigated": "challenge"})])
def test_a_refusal_or_a_missing_robots_file_isnt_tried_again(serve, capsys, answer):
    site = serve({"/a/": page(), "/b/": page(), "/robots.txt": answer})
    assert go() == 0
    assert site.requests.count("/robots.txt") == 1
    assert capsys.readouterr().out.count("refused to show this tool its robots.txt") == (0 if answer == 404 else 1)


def test_one_page_gets_the_second_try_too(serve, capsys):
    site = serve({"/a/": page(), "/robots.txt": [503, "User-agent: *\nAllow: /\n"]})
    assert cli.main(["check", f"{SITE}/a/", "--no-lookups", "--vocab", str(vocab.bundled_path())]) == 0
    assert site.requests.count("/robots.txt") == 2 and site.waits == [1.0]


# --- options ---

@pytest.mark.parametrize("args", [["check", "https://a.example", "--urls", "x.csv"], ["check", "--html-file", "a.html", "--urls", "x.csv"],
                                  ["check", "https://a.example", "--section", "/a/"], ["check", "https://a.example", "--site", "b.example"]])
def test_options_that_dont_go_together(args, capsys):
    with pytest.raises(SystemExit):
        cli.main(args)
    assert "--urls" in capsys.readouterr().err
