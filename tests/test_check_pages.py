"""The page check on made-up pages. Nothing here goes online."""

import json
import time

import httpx
import pytest

from conftest import FIXTURES, FakeFetcher, html
from ai_search_schema_markup_checker import vocab
from ai_search_schema_markup_checker.cli import check, check_file, main
from ai_search_schema_markup_checker.fetch import Page
from ai_search_schema_markup_checker.report import PROMISE, to_json, to_markdown, to_text

PAGES = FIXTURES / "html"
SITE = "https://fernquill-roofing.example"
OPEN = {f"{SITE}/robots.txt": "User-agent: *\nAllow: /\n", f"{SITE}/sitemap.xml": "<urlset></urlset>"}


@pytest.fixture(scope="module")
def words():
    return vocab.Vocab.load(vocab.bundled_path())


@pytest.fixture
def offline(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("something tried to go online")
    monkeypatch.setattr(httpx.Client, "send", refuse)
    monkeypatch.setattr(httpx, "get", refuse)
    monkeypatch.setenv("XDG_CACHE_HOME", "/nonexistent")
    for name in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "PERPLEXITY_API_KEY"):
        monkeypatch.delenv(name, raising=False)


def live(page, words, **extra):
    text = page if "<" in page else (PAGES / page).read_text()
    return check(f"{SITE}/", FakeFetcher({f"{SITE}/": text, **OPEN, **extra}), words, lookups=False)


def by_id(result):
    return {c.id: c for c in result.checks}


def parity(words, body, node=None, **fields):
    """The rows of the side-by-side table for one label and one visible sentence."""
    node = node or {"@type": "Organization", "@id": "#o", "name": "Fernquill Roofing", **fields}
    result = live(html({"@context": "https://schema.org", "@graph": [node]}, body=f"<h1>Fernquill Roofing</h1><p>{body}</p>"), words)
    found = by_id(result)["schema-matches-page"]
    return found, {f.name.split(" (")[0]: f.result for f in found.facts}


# --- the same fact, written another normal way ---

@pytest.mark.parametrize("label, page", [
    ("+1-503-555-0148", "(503) 555-0148"), ("+1-503-555-0148", "503.555.0148"), ("+1-503-555-0148", "1 503 555 0148"),
    ("5035550148", "503&nbsp;555&#8209;0148"), ("+1 503 555 0148", "503-555-0148 ext. 12"), ("503-555-0148 ext. 12", "(503) 555-0148"),
    ("tel:+15035550148", "503/555-0148"), ("Tel. 503-555-0148", "503 555 0148"), ("+1-503-555-0148", "503 &middot; 555 &middot; 0148"),
    ("+44 20 7946 0958", "020 7946 0958"), ("+44-20-7946-0958", "+44 (0)20 7946 0958"), ("+49 30 901820", "030 / 901820"),
    ("+353 1 555 0148", "01 555 0148"), ("020 7946 0958", "+44 20 7946 0958"), ("1-800-555-7663", "1-800-555-ROOF"), ("1-800-555-ROOF", "1-800-555-7663"),
])
def test_phone_formats_match(words, label, page):
    assert parity(words, f"Call {page} today.", telephone=label)[1]["phone number"] == "same"


@pytest.mark.parametrize("label, page", [
    ("1200.00", "$1,200"), ("1200", "1200.00 USD"), ("1200", "$1,200.00"), ("$1,200", "$1200"), (1200, "US$ 1,200"),
    ("1200", "<span>$</span>1,200"), ("29.99", "$29<sup>99</sup>"), ("1200", "$1.2k"), ("1200", "$900 to $1,200"),
    ("1200", "$900&ndash;1,200"), ("1200", "1,200 dollars"), ("1200", "$1,200/month"), ("1200", "from $1200+"),
])
def test_price_formats_match(words, label, page):
    node = {"@type": "Product", "name": "Inspection", "offers": {"@type": "Offer", "price": label, "priceCurrency": "USD"}}
    assert parity(words, f"An inspection costs {page}.", node)[1]["price"] == "same"


@pytest.mark.parametrize("label, page", [("1200.00", "1.200,00 &euro;"), ("1200", "1&nbsp;200 EUR"), ("49.9", "&euro;49,90"), ("1200", "1'200 EUR")])
def test_european_prices_match(words, label, page):
    node = {"@type": "Service", "name": "Inspection", "offers": {"@type": "Offer", "price": label, "priceCurrency": "EUR"}}
    assert parity(words, f"An inspection costs {page}.", node)[1]["price"] == "same"


@pytest.mark.parametrize("label, page", [
    ("O'Brien & Sons, Inc.", "O&rsquo;Brien &amp; Sons Inc"), ("O&#39;Brien &amp; Sons", "O'Brien and Sons"), ("J.D. Smith Co.", "JD Smith Company"),
    ("Fernquill LLC", "Fernquill, L.L.C."), ("Fernquill LLC", "Fernquill Limited Liability Company"), ("Smith-Jones", "Smith &ndash; Jones"),
    ("Café Olé", "Cafe Ole"), ("FERNQUILL ROOFS", "Fernquill Roofs&trade;"), ("Fernquill Roofs", "Fernquill <b>Ro</b>ofs"),
    ("\u6e2f\u5c4b\u6839", "\u6211\u5011\u662f\u6e2f\u5c4b\u6839\u516c\u53f8"),
])
def test_name_spellings_match(words, label, page):
    assert parity(words, f"We are {page} in Astoria.", legalName=label)[1]["legal name"] == "same"


@pytest.mark.parametrize("label, page", [
    ("1998-04-01", "Founded in 1998."), ("1998", "Since April 1, 1998."), ("April 1998", "Est. 1998"), ("1998", "Started in 1998. Moved in 2011."),
])
def test_dates_match(words, label, page):
    assert parity(words, page, foundingDate=label)[1]["founding date"] == "same"


@pytest.mark.parametrize("field, label, page", [
    ("streetAddress", "400 W Main St", "400 West Main Street"), ("streetAddress", "12 Fifth Avenue, Suite 4", "12 5th Ave., Ste 4"),
    ("streetAddress", "P.O. Box 12", "PO Box 12"), ("streetAddress", "9 Northeast Elm Road", "9 NE Elm Rd"),
    ("addressLocality", "Saint Paul", "St. Paul"), ("addressLocality", "Winston-Salem", "Winston Salem"),
    ("addressRegion", "OR", "Astoria, Oregon"), ("addressRegion", "Oregon", "Astoria, OR 97103"),
    ("postalCode", "97103-4410", "97103"), ("postalCode", "SW1A 1AA", "SW1A1AA"),
])
def test_address_spellings_match(words, field, label, page):
    found, _ = parity(words, f"Visit {page}.", address={"@type": "PostalAddress", field: label})
    assert [f.result for f in found.facts if f.name != "name"] == ["same"]


# --- real differences are still errors ---

@pytest.mark.parametrize("fields, page, row, result", [
    ({"telephone": "+1-503-555-0148"}, "Call 503-555-0199.", "phone number", "DIFFERENT"),
    ({"telephone": "+1-503-555-0148"}, "Come and see us.", "phone number", "MISSING"),
    ({"telephone": "+1-503-555-0148"}, "Order 9503555014877.", "phone number", "MISSING"),
    ({"email": "sales@fernquill.example"}, "Write presales@fernquill.example.", "email address", "DIFFERENT"),
    ({"foundingDate": "1998"}, "Founded in 1989.", "founding date", "DIFFERENT"),
    ({"legalName": "Fernquill Roofing Holdings"}, "We fix roofs.", "legal name", "MISSING"),
    ({"alternateName": "Fernq"}, "Fernquilling no doubts.", "other name", "MISSING"),
    ({"address": {"@type": "PostalAddress", "addressRegion": "OR"}}, "Roofs or gutters, in or out.", "state or region", "MISSING"),
])
def test_real_differences_are_errors(words, fields, page, row, result):
    found, rows = parity(words, page, **fields)
    assert rows[row] == result and found.errors


def test_a_street_number_is_not_mistaken_for_a_price(words):
    found = by_id(live("facts-only-in-labels.html", words))["schema-matches-page"]
    rows = {f.name: (f.labels, f.page, f.result) for f in found.facts}
    assert rows["price (Roof inspection)"] == ("1200.00 USD", "$1,500", "DIFFERENT")
    assert rows["phone number"] == ("+1-503-555-0148", "(503) 555-0199", "DIFFERENT")
    assert rows["founding date"] == ("1998", "not found", "MISSING")
    assert len(found.errors) == 3


# --- can't tell ---

def test_unclear_facts_are_left_to_a_person(words):
    result = live("facts-to-check-by-hand.html", words)
    found = by_id(result)["schema-matches-page"]
    assert not found.errors and not found.warnings and found.status == "hand"
    assert {f.name for f in found.facts if f.result == "check by hand"} == {
        "name", "phone number", "email address", "founding date", "street address", "state or region", "founder", "area served",
        "price (Roof inspection)"}
    text = to_text(result)
    assert "LOOK" in text and "9 to check by hand" in text and "and 1 more" in text


def test_hidden_email_from_cloudflare_is_by_hand(words):
    assert parity(words, "Write [email&#160;protected] now.", email="a@fernquill.example")[1]["email address"] == "check by hand"


def test_free_and_a_number_with_no_currency_are_by_hand(words):
    node = {"@type": "Service", "name": "Quote", "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"}}
    assert parity(words, "Quotes are free.", node)[1]["price"] == "check by hand"
    node["offers"]["price"] = "1200"
    assert parity(words, "Quote: 1,200", node)[1]["price"] == "check by hand"


# --- fully correct page, and levels ---

def test_the_same_facts_in_other_formats_reach_the_top_level(words):
    result = live("same-facts-other-formats.html", words)
    assert (result.error_count, result.warning_count, result.hand_count, result.level_reached()) == (0, 0, 0, 2), to_text(result, True)
    assert "registry.example.gov" in by_id(result)["identifiers"].summary


@pytest.mark.parametrize("page", ["same-facts-other-formats.html", "facts-only-in-labels.html"])
def test_llms_txt_changes_nothing_but_its_own_line(words, page):
    without, with_it = live(page, words), live(page, words, **{f"{SITE}/llms.txt": "# Fernquill Roofing"})
    assert by_id(without)["llms-txt"].summary != by_id(with_it)["llms-txt"].summary
    assert without.level_reached() == with_it.level_reached()
    assert [(c.id, c.score, c.status) for c in without.checks] == [(c.id, c.score, c.status) for c in with_it.checks]
    assert by_id(with_it)["llms-txt"].score is None


# --- a site that refuses this tool ---

@pytest.mark.parametrize("status", [401, 403, 406, 429])
def test_a_refusal_is_a_possible_block_and_never_a_level(words, status):
    result = check(f"{SITE}/", FakeFetcher({f"{SITE}/": (status, "no"), **OPEN}), words)
    checks = by_id(result)
    assert result.error_count == 0 and not result.level_known and result.level_reached() == -1
    assert "isn't proof that AI crawlers are blocked" in checks["page-loads"].warnings[0].message
    assert "When the two disagree" in checks["crawler-access"].warnings[0].message
    assert checks["sitemap"].status == "pass"
    assert {c.id for c in result.checks if c.skipped} == {"indexing-allowed", "text-without-javascript", "level-1", "level-2"}
    assert "Level: can't be worked out" in to_text(result)


def test_a_refusal_of_everything_blames_no_file(words):
    result = check(f"{SITE}/", FakeFetcher({f"{SITE}{p}": (403, "") for p in ("/", "/robots.txt", "/sitemap.xml", "/llms.txt")}), words)
    assert result.error_count == 0
    assert "couldn't be read" in by_id(result)["crawler-access"].warnings[0].message


def test_robots_that_blocks_a_crawler_is_still_an_error_behind_a_403(words):
    robots = {**OPEN, f"{SITE}/robots.txt": "User-agent: PerplexityBot\nDisallow: /\n"}
    result = check(f"{SITE}/", FakeFetcher({f"{SITE}/": (403, ""), **robots}), words)
    assert result.level_known and "PerplexityBot" in by_id(result)["crawler-access"].errors[0].message


def test_a_cloudflare_challenge_counts_as_a_refusal(words):
    class Challenge(FakeFetcher):
        def get(self, url):
            page = super().get(url)
            return Page(url, url, 503, "", {"cf-mitigated": "challenge"}) if url == f"{SITE}/" else page
    assert check(f"{SITE}/", Challenge(OPEN), words).error_count == 0


def test_a_good_page_still_carries_the_firewall_caveat(words):
    assert "firewall blocks AI crawlers" in by_id(live("same-facts-other-formats.html", words))["crawler-access"].not_checked


# --- labels ---

def test_labels_added_only_by_javascript(words):
    found = by_id(live("labels-added-by-javascript.html", words))["jsonld-present"]
    assert "writes JSON-LD after it loads" in found.warnings[0].message and "raw HTML" in found.errors[0].message


def test_tag_manager_is_named_only_when_there_are_no_labels(words):
    tag = '<script async src="https://www.googletagmanager.com/gtm.js?id=GTM-X"></script>'
    org = {"@context": "https://schema.org", "@type": "Organization", "@id": "#o", "name": "Fernquill Roofing"}
    assert "Google Tag Manager" in by_id(live(html(head=tag), words))["jsonld-present"].warnings[0].message
    assert not by_id(live(html(org, head=tag), words))["jsonld-present"].warnings


def test_a_type_with_a_charset_is_still_json_ld(words):
    org = {"@context": "https://schema.org", "@type": "Organization", "@id": "#o", "name": "Fernquill Roofing"}
    page = html(org).replace("application/ld+json", "application/ld+json; charset=utf-8")
    assert not by_id(live(page, words))["jsonld-present"].findings


def test_next_js_copy_of_the_labels_is_not_a_false_alarm(words):
    copy = '<script>self.__next_f.push([1,"application/ld+json"])</script>'
    org = {"@context": "https://schema.org", "@type": "Organization", "@id": "#o", "name": "Fernquill Roofing"}
    assert not by_id(live(html(org, head=copy), words))["jsonld-present"].warnings
    assert by_id(live(html(head=copy), words))["jsonld-present"].warnings


def test_two_companies_cant_both_own_the_site(words):
    def graph(**more):
        return html({"@context": "https://schema.org", "@graph": [
            {"@type": "Organization", "@id": "#a", "name": "Fernquill Roofing", "url": SITE},
            {"@type": "Organization", "@id": "#b", "name": "Pine Web Studio", "url": SITE, **more}]}, body="Fernquill Roofing, Pine Web Studio")
    assert "2 companies in the labels" in by_id(live(graph(), words))["identity-node"].warnings[0].message
    assert not by_id(live(graph(parentOrganization={"@id": "#a"}), words))["identity-node"].warnings


@pytest.mark.parametrize("label, body, status, text", [
    ("Not the Ohio firm.", "Fernquill Roofing. Not the Ohio firm.", "pass", ""),
    ("Not the Ohio firm.", "word " * 400 + "Not the Ohio firm.", "hand", "nearer the top"),
    ("We are not the Ohio firm.", "Fernquill is not to be confused with Fernquill of Ohio.", "hand", "both say the same thing"),
    ("Not the Ohio firm.", "Fernquill Roofing.", "warn", "isn't on the visible page"),
    (None, "Fernquill is not affiliated with Fernquill of Ohio.", "warn", "Copy that into the labels"),
])
def test_not_to_be_confused_with(words, label, body, status, text):
    org = {"@context": "https://schema.org", "@type": "Organization", "@id": "#o", "name": "Fernquill"}
    if label:
        org["disambiguatingDescription"] = label
    found = by_id(live(html(org, body=body), words))["disambiguation"]
    assert found.status == status and (not text or text in found.findings[0].message)


# --- a person and their company, and entries that point to each other ---

def pair(person_name="Mira Quill", links=("https://profiles.example/mira",), **company):
    return {"@context": "https://schema.org", "@graph": [
        {"@type": "Organization", "@id": "#org", "name": "Mira Quill", "url": SITE, **company},
        {"@type": "Person", "@id": "#mira", "name": person_name, "url": f"{SITE}/about", "sameAs": list(links)}]}


def test_profile_links_on_a_person_who_works_under_their_own_name(words):
    found = by_id(live(html(pair(founder={"@id": "#mira"}), body="Mira Quill"), words))["same-as"]
    assert (found.status, found.score) == ("hand", 10) and "on the person" in found.findings[0].message
    graph = pair()
    graph["@graph"][1]["worksFor"] = {"@id": "#org"}
    assert by_id(live(html(graph, body="Mira Quill"), words))["same-as"].status == "hand"


@pytest.mark.parametrize("graph", [
    pair(), pair("Dana Whitlock", founder={"@id": "#mira"}), pair(links=(), founder={"@id": "#mira"}), pair(founder={"@id": "#nobody"}),
])
def test_other_companies_still_need_their_own_profile_links(words, graph):
    assert "no sameAs links" in by_id(live(html(graph, body="Mira Quill, Dana Whitlock"), words))["same-as"].errors[0].message


def test_a_dead_profile_link_on_the_person_is_found(words):
    pages = FakeFetcher({f"{SITE}/": html(pair(founder={"@id": "#mira"}), body="Mira Quill"), **OPEN})
    assert "is gone (HTTP 404)" in by_id(check(f"{SITE}/", pages, words))["same-as"].errors[0].message


def test_facts_behind_an_id_are_compared(words):
    graph = pair("Dana Whitlock", founder={"@id": "#mira"}, address={"@id": "#place"})
    graph["@graph"].append({"@type": "PostalAddress", "@id": "#place", "addressLocality": "Astoria"})
    rows = {f.name: f.result for f in by_id(live(html(graph, body="Mira Quill, run by Dana Whitlock."), words))["schema-matches-page"].facts}
    assert rows["founder"] == "same" and rows["city"] == "MISSING"


def test_service_names_are_compared_but_never_an_error(words):
    graph = pair()
    graph["@graph"] += [{"@type": "Service", "@id": f"#s{n}", "name": name, "provider": {"@id": "#org"}} for n, name in enumerate(["Roof tune-up", "Attic survey"])]
    found = by_id(live(html(graph, body="Mira Quill offers a roof tune-up."), words))["schema-matches-page"]
    assert [(f.labels, f.result) for f in found.facts if f.name == "service or product"] == [("Roof tune-up", "same"), ("Attic survey", "check by hand")]
    assert not found.errors


# --- saved files ---

def test_a_saved_file_goes_nowhere_and_lists_what_it_skipped(offline, capsys):
    assert main(["check", "--html-file", str(PAGES / "same-facts-other-formats.html"), "--format", "json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert {c["id"] for c in data["checks"] if c["skipped"]} == {"page-loads", "crawler-access", "sitemap", "llms-txt"}
    assert all(c["score"] is None and c["status"] == "skip" for c in data["checks"] if c["skipped"] and c["level"] is not None)
    assert data["level"] is None and data["level_known"] is False and data["errors"] == 0
    partly = {c["id"] for c in data["checks"] if c["not_checked"] and not c["skipped"]}
    assert {"indexing-allowed", "vocabulary", "same-as"} <= partly


def test_a_saved_file_with_errors(offline, capsys):
    assert main(["check", "--html-file", str(PAGES / "facts-only-in-labels.html")]) == 1
    out = capsys.readouterr().out
    assert "3 checks skipped" in out and "found errors at L1 and L2" in out


def test_the_address_of_a_saved_file(offline, tmp_path, words):
    page = tmp_path / "page.html"
    page.write_text(html({"@context": "https://schema.org", "@type": "Organization", "@id": "#o", "name": "Acme", "url": "https://acme.example"}, body="Acme"))
    unknown = check_file(str(page), "", words)
    assert "address is unknown" in unknown.notes[0] and by_id(unknown)["identity-node"].not_checked
    assert not by_id(unknown)["identity-node"].warnings
    assert by_id(check_file(str(page), "other.example", words))["identity-node"].warnings


@pytest.mark.parametrize("content", [None, b"", b"just words"])
def test_a_file_that_cant_be_used_gets_a_plain_message(offline, tmp_path, capsys, content):
    page = tmp_path / "page.html"
    if content is not None:
        page.write_bytes(content)
    assert main(["check", "--html-file", str(page)]) == 2
    out = capsys.readouterr()
    assert out.out == "" and out.err.startswith(f"Couldn't read {page}: ")


def test_an_older_text_encoding_is_read(offline, tmp_path, words):
    page = tmp_path / "page.html"
    page.write_bytes('<html><head><meta charset="windows-1252"></head><body>Café</body></html>'.encode("cp1252"))
    assert by_id(check_file(str(page), "", words))["text-without-javascript"].summary == "1 word in the raw HTML."


def test_check_needs_a_page(capsys):
    with pytest.raises(SystemExit):
        main(["check"])
    assert "--html-file" in capsys.readouterr().err


@pytest.mark.parametrize("body", ["menu item words " * 20000, "x" * 200000, "5 " * 60000, "$45 roof " * 20000])
def test_a_huge_page_finishes_quickly(words, body):
    offers = [{"@type": "Offer", "name": f"P{n}", "price": str(n), "priceCurrency": "USD"} for n in range(100, 200)]
    org = {"@context": "https://schema.org", "@type": "Organization", "@id": "#o", "name": "Zed", "telephone": "+1 503 555 0148",
           "email": "a@b.example", "foundingDate": "1998", "makesOffer": offers}
    page = html(org, body=body)
    start = time.monotonic()
    live(page, words)
    assert time.monotonic() - start < 10


# --- reports ---

def test_every_report_opens_with_the_promise(words):
    results = [live("same-facts-other-formats.html", words), live("facts-only-in-labels.html", words),
               check(f"{SITE}/", FakeFetcher({f"{SITE}/": (500, "")}), words), check(f"{SITE}/", FakeFetcher({f"{SITE}/": (403, "")}), words)]
    for result in results:
        assert to_text(result).splitlines()[1] == PROMISE
        assert to_markdown(result).splitlines()[2] == f"**{PROMISE}**"
        assert next(iter(json.loads(to_json(result)).items())) == ("promise", PROMISE)


def test_a_long_list_of_matches_is_folded(words):
    offers = [{"@type": "Offer", "name": f"Plan {n}", "price": str(n), "priceCurrency": "USD"} for n in range(101, 121)]
    node = {"@type": "Service", "name": "Care", "offers": offers}
    result = live(html({"@context": "https://schema.org", **node}, body=" ".join(f"${n}" for n in range(102, 121))), words)
    text = to_text(result)
    assert "19 more facts match" in text and "Plan 101" in text and "Plan 102" not in text and "Plan 102" in to_text(result, verbose=True)
    assert "19 more facts match" in to_markdown(result)
