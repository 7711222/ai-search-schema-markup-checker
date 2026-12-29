import copy
import json

from conftest import BODY, ORG, SITE, html, site

from ai_search_schema_markup_checker.cli import check
from ai_search_schema_markup_checker.identified import lei_checksum_ok
from ai_search_schema_markup_checker.report import to_json, to_markdown, to_text


def run(fetcher, schema, lookups=True):
    return check(f"{SITE}/", fetcher, schema, lookups=lookups)


def by_id(result):
    return {c.id: c for c in result.checks}


def messages(result, check_id):
    return " | ".join(f.message for f in by_id(result)[check_id].findings)


def test_clean_site_reaches_l2(schema):
    result = run(site(html(ORG, BODY)), schema)
    assert result.error_count == 0, to_text(result, verbose=True)
    assert result.level_reached() == 2


def test_page_error_stops_at_l0(schema):
    fetcher = site(html(ORG, BODY))
    fetcher.pages[f"{SITE}/"] = (500, "")
    result = run(fetcher, schema)
    assert result.level_reached() == -1
    assert [c.id for c in result.checks] == ["page-loads"]


def test_blocked_answer_crawler_is_an_error_training_crawler_is_not(schema):
    robots = "User-agent: GPTBot\nDisallow: /\n\nUser-agent: PerplexityBot\nDisallow: /\n\nUser-agent: *\nAllow: /\n"
    result = run(site(html(ORG, BODY), robots=robots), schema)
    access = by_id(result)["crawler-access"]
    assert [f.message for f in access.errors] == ["robots.txt blocks PerplexityBot from this page."]
    assert "GPTBot" in messages(result, "crawler-access")
    assert result.level_reached() == -1


def test_robots_server_error_means_blocked(schema):
    result = run(site(html(ORG, BODY), robots=(503, "")), schema)
    assert by_id(result)["crawler-access"].errors


def test_robots_404_means_allowed(schema):
    fetcher = site(html(ORG, BODY))
    del fetcher.pages[f"{SITE}/robots.txt"]
    result = run(fetcher, schema)
    assert not by_id(result)["crawler-access"].errors


def test_noindex_is_an_error(schema):
    result = run(site(html(ORG, BODY, head='<meta name="robots" content="noindex, follow">')), schema)
    assert by_id(result)["indexing-allowed"].errors


def test_javascript_only_page(schema):
    page = '<html><head><title>App</title><script src="/app.js"></script></head><body><div id="root"></div></body></html>'
    result = run(site(page), schema)
    assert by_id(result)["text-without-javascript"].errors
    assert by_id(result)["jsonld-present"].errors


def test_broken_json_is_reported(schema):
    result = run(site(html(ORG, BODY, raw_jsonld='{"@type": "Organization", "name": "Acme",}')), schema)
    assert "isn't valid JSON" in messages(result, "jsonld-present")


def test_invalid_properties_on_organization(schema):
    org = copy.deepcopy(ORG)
    org.update({"successorOf": "Old Acme", "branchCode": "7", "priceRange": "$$", "about": "valves"})
    result = run(site(html(org, BODY)), schema)
    text = messages(result, "vocabulary")
    for prop in ("successorOf", "branchCode", "priceRange", "about"):
        assert f'"{prop}" isn\'t a property of Organization' in text
    assert result.level_reached() == 0


def test_valid_newer_properties_pass(schema):
    org = copy.deepcopy(ORG)
    org.update({"parentOrganization": {"@type": "Organization", "name": "Acme Holdings"},
                "additionalType": "https://www.wikidata.org/wiki/Q4830453",
                "hasOfferCatalog": {"@type": "OfferCatalog", "name": "Valves"}})
    result = run(site(html(org, BODY)), schema)
    assert not by_id(result)["vocabulary"].errors, messages(result, "vocabulary")


def test_superseded_and_unknown_terms(schema):
    org = copy.deepcopy(ORG)
    org["@type"] = "LocalBusiness"
    org["branchOf"] = {"@type": "Organization", "name": "Acme Holdings"}
    org["specialty"] = "valves"
    org["address"]["@type"] = "PostalAdress"
    result = run(site(html(org, BODY)), schema)
    text = messages(result, "vocabulary")
    assert '"branchOf" has been replaced by "parentOrganization"' in text
    assert 'Unknown type "PostalAdress"' in text


def test_missing_id_and_name(schema):
    org = copy.deepcopy(ORG)
    del org["@id"]
    del org["name"]
    result = run(site(html(org, BODY)), schema)
    text = messages(result, "identity-node")
    assert "no name" in text and "no @id" in text


def test_schema_only_facts_fail_parity(schema):
    org = copy.deepcopy(ORG)
    org["telephone"] = "+1-614-555-0199"
    org["foundingDate"] = "1979"
    result = run(site(html(org, BODY)), schema)
    text = messages(result, "schema-matches-page")
    assert "telephone" in text and "foundingDate" in text
    assert "streetAddress" not in text  # "400 W Main St" matches "400 West Main Street"
    assert "addressRegion" not in text  # "OH" matches "Ohio"


def test_conflicting_nodes(schema):
    second = {"@context": "https://schema.org", "@type": "Organization", "@id": ORG["@id"],
              "name": "Acme Valve Company", "telephone": "+1 614 555 0142"}
    result = run(site(html([ORG, second], BODY)), schema)
    text = messages(result, "no-conflicts")
    assert "disagree on name" in text
    assert "telephone" not in text  # same number, different formatting


def test_disconnected_node_is_a_warning(schema):
    page = {"@context": "https://schema.org", "@type": "WebPage", "name": "Home"}
    result = run(site(html([ORG, page], BODY)), schema)
    assert by_id(result)["connected-graph"].warnings
    linked = dict(page, publisher={"@id": ORG["@id"]})
    result = run(site(html([ORG, linked], BODY)), schema)
    assert not by_id(result)["connected-graph"].findings


def test_graph_form_is_read(schema):
    graph = {"@context": "https://schema.org", "@graph": [
        {k: v for k, v in ORG.items() if k != "@context"},
        {"@type": "WebSite", "url": f"{SITE}/", "publisher": {"@id": ORG["@id"]}},
    ]}
    result = run(site(html(graph, BODY)), schema)
    assert result.level_reached() == 2, to_text(result, verbose=True)


def test_dead_same_as_and_wrong_wikidata(schema):
    org = copy.deepcopy(ORG)
    org["sameAs"] = ["https://www.linkedin.com/company/acme-valve-example",
                     "https://twitter.example/acme-gone", "https://www.wikidata.org/wiki/Q999"]
    wikidata = json.dumps({"entities": {"Q999": {"labels": {"en": {"value": "Acme Valve Repair"}}, "aliases": {}}}})
    extra = {"https://twitter.example/acme-gone": (404, ""),
             "https://www.wikidata.org/wiki/Special:EntityData/Q999.json": wikidata,
             "https://www.wikidata.org/wiki/Q999": "<html></html>"}
    result = run(site(html(org, BODY), extra=extra), schema)
    assert "is gone (HTTP 404)" in messages(result, "same-as")
    assert "LinkedIn" not in messages(result, "same-as") or "Couldn't confirm" in messages(result, "same-as")
    assert "Q999 is named Acme Valve Repair" in messages(result, "identifiers")


def test_no_lookups_fetches_nothing_outside(schema):
    fetcher = site(html(ORG, BODY))
    run(fetcher, schema, lookups=False)
    assert all(url.startswith(SITE) for url in fetcher.requested)


def test_lei_checksum():
    assert lei_checksum_ok("5493001KJTIIGC8Y1R12")  # Bloomberg Finance L.P. in the GLEIF register (checked 2026-12-16)
    assert not lei_checksum_ok("5493001KJTIIGC8Y1R13")
    assert not lei_checksum_ok("TOO-SHORT")


def test_reports_render(schema):
    result = run(site(html(ORG, BODY)), schema)
    assert "Level: L2 Identified" in to_text(result)
    assert json.loads(to_json(result))["level"] == 2
    assert "| L0 |" in to_markdown(result)


def test_person_and_org_may_share_a_name_two_orgs_may_not(schema):
    person = {"@context": "https://schema.org", "@type": "Person", "@id": f"{SITE}/#person", "name": "Acme Valve Co"}
    result = run(site(html([ORG, person], BODY)), schema)
    assert not by_id(result)["no-conflicts"].findings
    twin = {"@context": "https://schema.org", "@type": "Corporation", "@id": f"{SITE}/#corp", "name": "Acme Valve Co"}
    result = run(site(html([ORG, twin], BODY)), schema)
    assert "2 Organization nodes share one name" in messages(result, "no-conflicts")


def test_jsonld_block_is_not_counted_as_javascript(schema):
    short = "<p>Acme Valve Co makes valves.</p>"
    result = run(site(html(ORG, short)), schema)
    assert not by_id(result)["text-without-javascript"].errors


def test_jsonld_written_by_a_script_is_flagged(schema):
    script = "<script>var s=document.createElement('script');s.type='application/ld+json';document.head.appendChild(s);</script>"
    result = run(site(html(ORG, BODY, head=script)), schema)
    assert "writes JSON-LD after it loads" in messages(result, "jsonld-present")


def test_llms_txt_never_changes_the_level(schema):
    without = run(site(html(ORG, BODY)), schema)
    with_file = run(site(html(ORG, BODY), extra={f"{SITE}/llms.txt": "# Acme"}), schema)
    assert by_id(without)["llms-txt"].status == "info"
    assert "Found /llms.txt" in messages(with_file, "llms-txt")
    assert without.level_reached() == with_file.level_reached() == 2


# BUILD-PLAN Step 7. More pages like these are in test_check_pages.py.

def test_a_fact_only_in_the_labels_is_an_error(schema):
    result = run(site(html(ORG, BODY.replace("Founded in 1987. ", ""))), schema)
    found = by_id(result)["schema-matches-page"]
    assert "foundingDate" in found.errors[0].message and len(found.errors) == 1
    assert result.level_reached() == 0


def test_a_price_that_differs_from_the_page_is_an_error_shown_side_by_side(schema):
    product = {"@type": "Product", "@id": f"{SITE}/#valve", "name": "Ball valve", "brand": {"@id": ORG["@id"]},
               "offers": {"@type": "Offer", "price": "1200.00", "priceCurrency": "USD"}}
    graph = {"@context": "https://schema.org", "@graph": [{k: v for k, v in ORG.items() if k != "@context"}, product]}
    result = run(site(html(graph, BODY + "<p>The ball valve costs $1,500.</p>")), schema)
    assert [e.message for e in by_id(result)["schema-matches-page"].errors] == [
        'The labels say the price of Ball valve is "1200.00 USD", but the page shows "$1,500" and not that value.']
    row = next(line for line in to_text(result).splitlines() if "price (Ball valve)" in line and "DIFFERENT" in line)
    assert row.split("  ")[-1] == "DIFFERENT" and "1200.00 USD" in row and "$1,500" in row
    same = run(site(html(graph, BODY + "<p>The ball valve costs $1,200.</p>")), schema)
    assert same.error_count == 0


def test_a_missing_llms_txt_changes_no_level(schema):
    without = run(site(html(ORG, BODY)), schema)
    with_it = run(site(html(ORG, BODY), extra={f"{SITE}/llms.txt": "# Acme"}), schema)
    assert without.level_reached() == with_it.level_reached() == 2
    assert [c.score for c in without.checks] == [c.score for c in with_it.checks]


def test_robots_allows_but_the_site_answers_403(schema):
    pages = site(html(ORG, BODY))
    pages.pages[f"{SITE}/"] = (403, "Forbidden")
    result = run(pages, schema)
    warnings = [w.message for c in result.checks for w in c.warnings]
    assert result.error_count == 0 and not result.level_known
    assert any("robots.txt says crawlers may read this page, but the site refused this tool" in w for w in warnings)
    assert any("isn't proof that AI crawlers are blocked" in w for w in warnings)
