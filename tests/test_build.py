import copy
import html as htmllib
import json
from pathlib import Path

import pytest
import yaml
from conftest import ROBOTS_OK, SITEMAP, FakeFetcher

from ai_search_schema_markup_checker import build
from ai_search_schema_markup_checker.cli import check, main, wikidata_ids
from ai_search_schema_markup_checker.facts import FactError, parse
from ai_search_schema_markup_checker.report import to_text

ROOT = Path(__file__).parent.parent
EXAMPLE = ROOT / "examples" / "facts.yaml"
URL = "https://acme-valve.example/"


def example() -> dict:
    return yaml.safe_load(EXAMPLE.read_text())


def page_with(snippet: str) -> str:
    return f"<html><head><title>Acme Valve Co</title></head><body><h1>Acme Valve Co</h1>{snippet}</body></html>"


def checked(data, schema):
    facts = parse(data, schema)
    fetcher = FakeFetcher({
        URL: page_with(build.snippet(facts)),
        URL + "robots.txt": ROBOTS_OK,
        URL + "sitemap.xml": SITEMAP,
    })
    return check(URL, fetcher, schema, lookups=False)


def test_example_snippet_passes_check(schema):
    """The v0.2 bar: a fact file produces a valid snippet whose visible paragraph passes parity."""
    result = checked(example(), schema)
    assert result.error_count == 0, to_text(result, verbose=True)
    assert result.warning_count == 0, to_text(result, verbose=True)
    assert result.level_reached() == 2


def test_minimal_fact_file_passes_described(schema):
    data = {"company": {"name": "Tiny Co", "url": URL, "description": "Tiny Co makes widgets."}}
    result = checked(data, schema)
    by_id = {c.id: c for c in result.checks}
    for check_id in ("jsonld-present", "identity-node", "vocabulary", "connected-graph", "no-conflicts", "schema-matches-page"):
        assert not by_id[check_id].findings or by_id[check_id].status == "pass", to_text(result, verbose=True)
    assert result.level_reached() == 1  # no profiles yet, so not L2


def test_every_schema_fact_is_in_the_paragraph(schema):
    facts = parse(example(), schema)
    visible = htmllib.unescape(build.paragraph(facts))
    for value in ("Acme Valve Company, Inc.", "Acme Valves", "1987", "+1-614-555-0142", "sales@acme-valve.example",
                  "400 West Main Street", "Acme Valve Co Houston plant", "Stainless steel ball valves",
                  "pressure-tests every valve", "Acme Valve Repair"):
        assert value in visible


def test_graph_uses_the_planned_properties(schema):
    graph = build.graph(parse(example(), schema))
    org, location = graph["@graph"]
    assert org["disambiguatingDescription"].startswith("Acme Valve Co is not to be confused with Acme Valve Repair")
    assert org["additionalType"] == "https://www.wikidata.org/wiki/Q4830453"
    assert location["parentOrganization"] == {"@id": org["@id"]}
    service = org["hasOfferCatalog"]["itemListElement"][0]["itemOffered"]
    assert service["additionalType"] == "https://www.wikidata.org/wiki/Q1517381"
    assert len(service["hasOfferCatalog"]["itemListElement"]) == 2


def test_credit_is_nofollow():
    assert 'rel="nofollow"' in build.credit()
    assert build.REPO_URL in build.credit()


def test_script_cannot_be_closed_by_a_value(schema):
    data = example()
    data["company"]["description"] = "Valves </script><script>alert(1)</script>"
    snippet = build.jsonld_script(parse(data, schema))
    assert snippet.count("</script>") == 1
    assert "<script>alert" not in build.paragraph(parse(data, schema))


@pytest.mark.parametrize("change, message", [
    (lambda c: c.pop("name"), "`name` is required"),
    (lambda c: c.update(url="acme-valve.example"), "must be a full address"),
    (lambda c: c.update(type="Valve"), "isn't a schema.org"),
    (lambda c: c.update(type="Product"), "isn't a kind of Organization"),
    (lambda c: c.update(concepts=["ball valve"]), "isn't a Wikidata ID"),
    (lambda c: c.update(profiles=["https://acme-valve.example/about"]), "on the company's own site"),
    (lambda c: c.update(profiles=["https://www.wikidata.org/wiki/Q1"]), "identifiers.wikidata"),
    (lambda c: c.update(identifiers={"lei": "5493001KJTIIGC8Y1R13"}), "isn't valid"),
    (lambda c: c.update(founded="the eighties"), "must be a year"),
    (lambda c: c.update(not_to_be_confused_with=[{"name": "Acme Valve Repair"}]), "`difference` is required"),
])
def test_bad_fact_files_are_explained(schema, change, message):
    data = copy.deepcopy(example())
    change(data["company"])
    with pytest.raises(FactError) as exc:
        parse(data, schema)
    assert message in str(exc.value)


def test_all_problems_reported_at_once(schema):
    with pytest.raises(FactError) as exc:
        parse({"company": {}}, schema)
    assert len(exc.value.problems) == 3  # name, url, description


def test_wikidata_ids_include_nested_offerings(schema):
    assert wikidata_ids(parse(example(), schema)) == ["Q4830453", "Q1517381"]


def test_packaged_example_matches_repo_example():
    packaged = ROOT / "src" / "ai_search_schema_markup_checker" / "example_facts.yaml"
    assert packaged.read_text() == EXAMPLE.read_text()


def test_cli_build_and_init(tmp_path, schema, capsys):
    out = tmp_path / "snippet.html"
    assert main(["build", str(EXAMPLE), "--no-lookups", "-o", str(out)]) == 0
    text = out.read_text()
    assert text.count('<script type="application/ld+json">') == 1 and "proof-credit" in text
    assert main(["build", str(EXAMPLE), "--no-lookups", "--part", "jsonld"]) == 0
    assert json.loads(capsys.readouterr().out.split(">", 1)[1].rsplit("<", 1)[0])["@graph"]
    starter = tmp_path / "facts.yaml"
    assert main(["init", str(starter)]) == 0
    assert main(["init", str(starter)]) == 2  # never overwrites
    bad = tmp_path / "bad.yaml"
    bad.write_text("company: {}\n")
    assert main(["build", str(bad), "--no-lookups"]) == 2
