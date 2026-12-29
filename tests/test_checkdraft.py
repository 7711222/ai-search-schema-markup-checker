"""Built pages for the three first cases, and drafts that must fail."""

import json
from pathlib import Path

import pytest
import yaml

from ai_search_schema_markup_checker.cli import main

ROOT = Path(__file__).parent.parent
FACTS = ROOT / "examples" / "facts.example.yaml"


@pytest.fixture(autouse=True)
def repo(monkeypatch):
    monkeypatch.chdir(ROOT)
    monkeypatch.setattr("socket.socket", lambda *_, **__: pytest.fail("a page command used the network"))


def build(tmp_path, page, name, *extra):
    return main(["build", "--facts", str(FACTS), "--page", page, "--out", str(tmp_path / name), *extra])


def test_northtown_and_southtown(tmp_path, capsys):
    assert build(tmp_path, "/locations/northtown/", "north") == 0
    assert capsys.readouterr().out.strip() == "Parity OK: 7 facts in the markup, 7 in the visible text. Left out as unsure: 0."
    assert build(tmp_path, "/locations/southtown/", "south") == 0
    assert capsys.readouterr().out.strip() == "Parity OK: 6 facts in the markup, 6 in the visible text. Left out as unsure: 1."
    assert "+1-555-0101" not in (tmp_path / "south" / "snippet.jsonld").read_text(encoding="utf-8")
    assert main(["check-draft", "--dir", str(tmp_path / "north"), "--facts", str(FACTS)]) == 0
    assert capsys.readouterr().out.strip() == "Draft OK"


def test_the_three_first_cases(tmp_path):
    assert build(tmp_path, "/", "home", "--case", "similar-names") == 0
    assert build(tmp_path, "/about/founder/", "founder", "--case", "person-and-company") == 0
    assert build(tmp_path, "/locations/northtown/", "location", "--case", "several-locations") == 0
    for name in ("home", "founder", "location"):
        assert main(["check-draft", "--dir", str(tmp_path / name), "--facts", str(FACTS)]) == 0
        visible = (tmp_path / name / "visible.md").read_text(encoding="utf-8")
        assert "#organization" not in visible and "Q" not in visible.split()


def test_breadcrumbs_are_not_counted(tmp_path, capsys):
    assert main(["bible", "--urls", str(ROOT / "examples" / "urls.example.csv"), "--facts", str(FACTS),
                 "--out", str(tmp_path / "plan")]) == 0
    capsys.readouterr()
    assert build(tmp_path, "/locations/northtown/", "with-plan", "--plan", str(tmp_path / "plan" / "schema-plan.yaml")) == 0
    assert capsys.readouterr().out.startswith("Parity OK")
    assert "BreadcrumbList" in (tmp_path / "with-plan" / "snippet.jsonld").read_text(encoding="utf-8")
    assert main(["check-draft", "--dir", str(tmp_path / "with-plan"), "--facts", str(FACTS)]) == 0


def _draft(tmp_path, markup, visible):
    folder = tmp_path / "draft"
    folder.mkdir()
    (folder / "snippet.jsonld").write_text(markup, encoding="utf-8")
    (folder / "visible.md").write_text(visible, encoding="utf-8")
    return folder


@pytest.mark.parametrize("markup, visible, says", [
    ('{"@type":"Organization","name":"Example Pump Service","headquarters":"Northtown"}', "Example Pump Service Northtown", "Unknown property"),
    ('{"@type":"Organization","name":"Example Pump Service","telephone":"+1-555-0100"}', "Example Pump Service", "not in the visible text"),
    ('{"@type":"Organization","name":"Example Pump Service"}', "Example Pump Services", "spelled differently"),
    ('{"@type":"Organization","name":"Example Pump Service","legalName":"Not In The File"}', "Example Pump Service Not In The File", "not in the fact file"),
])
def test_a_bad_draft_fails(tmp_path, capsys, markup, visible, says):
    folder = _draft(tmp_path, markup, visible)
    assert main(["check-draft", "--dir", str(folder), "--facts", str(FACTS)]) == 1
    assert says in capsys.readouterr().err


def test_a_build_is_not_overwritten(tmp_path, capsys):
    assert build(tmp_path, "/locations/northtown/", "north") == 0
    assert build(tmp_path, "/locations/northtown/", "north") == 2
    assert "never overwritten" in capsys.readouterr().err


def test_page_commands_do_not_import_the_network():
    import ai_search_schema_markup_checker.build as build_mod
    import ai_search_schema_markup_checker.checkdraft as draft
    for module in (build_mod, draft):
        text = Path(module.__file__).read_text(encoding="utf-8")
        for word in ("httpx", "urllib", "requests", "openai", "anthropic"):
            assert word not in text


# The seven bugs found in the December 29, 2026 review. Each test below fails on the code before the fix.

def fact_file(tmp_path, change=None, old="", new=""):
    text = FACTS.read_text(encoding="utf-8")
    if old:
        assert old in text
        text = text.replace(old, new, 1)
    data = yaml.safe_load(text)
    if change:
        change(data)
        text = yaml.safe_dump(data, sort_keys=False, allow_unicode=True)
    path = tmp_path / "facts.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def page(tmp_path, facts, path, name="page"):
    """Build one page. Returns its markup nodes, its visible text and its folder."""
    folder = tmp_path / name
    assert main(["build", "--facts", str(facts), "--page", path, "--out", str(folder)]) == 0
    graph = json.loads((folder / "snippet.jsonld").read_text(encoding="utf-8"))["@graph"]
    return graph, (folder / "visible.md").read_text(encoding="utf-8").strip(), folder


def draft_result(folder, facts, capsys):
    capsys.readouterr()
    code = main(["check-draft", "--dir", str(folder), "--facts", str(facts)])
    said = capsys.readouterr()
    return code, said.out + said.err


# 1. Only a founder is called the founder.

@pytest.mark.parametrize("change, sentence", [
    ({"role": "sales manager"}, "Pat Example's role at Example Pump Service is sales manager."),
    ({"role": "assistant to the founder"}, "Pat Example's role at Example Pump Service is assistant to the founder."),
    ({"unsure": ["role"]}, "Pat Example works for Example Pump Service."),
    ({"unsure": ["role", "works_for"]}, "This page is about Pat Example."),
])
def test_only_a_founder_is_called_the_founder(tmp_path, capsys, change, sentence):
    facts = fact_file(tmp_path, lambda d: d["people"][0].update(change))
    graph, visible, folder = page(tmp_path, facts, "/about/founder/")
    assert visible == sentence
    assert not any("founder" in node for node in graph)
    assert draft_result(folder, facts, capsys) == (0, "Draft OK\n")


@pytest.mark.parametrize("role, sentence", [
    ("founder", "Pat Example is the founder of Example Pump Service."),
    ("Co-founder", "Pat Example is a co-founder of Example Pump Service."),
    ("founder and CEO", "Pat Example's role at Example Pump Service is founder and CEO."),
])
def test_a_founder_is_linked_as_the_founder(tmp_path, capsys, role, sentence):
    facts = fact_file(tmp_path, lambda d: d["people"][0].update(role=role))
    graph, visible, folder = page(tmp_path, facts, "/about/founder/")
    assert visible == sentence and graph[0]["founder"] == {"@id": graph[1]["@id"]}
    assert draft_result(folder, facts, capsys) == (0, "Draft OK\n")


# 2. The draft checker compares each fact with the entity it describes.

ORG = {"@type": "Organization", "@id": "https://example.com/#organization", "name": "Example Pump Service"}
SOUTH = {"@type": "LocalBusiness", "@id": "https://example.com/locations/southtown/#location",
         "name": "Example Pump Service Southtown"}
PAT = {"@type": "Person", "@id": "https://example.com/about/founder/#person", "name": "Pat Example"}
NAME, SOUTH_NAME = "Example Pump Service.", "Example Pump Service Southtown."


@pytest.mark.parametrize("markup, visible, says", [
    ({**SOUTH, "telephone": "+1-555-0101"}, SOUTH_NAME + " +1-555-0101", "marked unsure"),
    ({**SOUTH, "telephone": "+1-555-0100"}, SOUTH_NAME + " +1-555-0100", "belongs to Example Pump Service Northtown"),
    (SOUTH, SOUTH_NAME + " Call +1-555-0101.", 'visible text says "+1-555-0101", which is marked unsure'),
    ({"@type": "Organization", "name": "Example Pump Supply"}, "Example Pump Supply", "not in the fact file"),
    ({**ORG, "name": "Pat Example"}, "Pat Example", "belongs to Pat Example"),
    ({**ORG, "@id": "https://example.com/#other"}, NAME, "is not in the fact file"),
    ({**ORG, "@type": ["Organization", "PumpWizard"]}, NAME, 'Unknown type "PumpWizard"'),
    ({**ORG, "@type": "Person"}, NAME, "is listed as organization in the fact file"),
    ({"@type": "Offer", "name": "Pump repair", "price": 99}, "Pump repair 99", '"99" (price)'),
    ({**ORG, "sameAs": ["https://www.linkedin.com/company/not-ours"]}, NAME, "not-ours"),
    ({**ORG, "jobTitle": "founder"}, NAME + " founder", "can't be used on Organization"),
    ({**ORG, "disambiguatingDescription": "Example Pump Service won an award."}, "Example Pump Service won an award.",
     "won an award"),
    ({**ORG, "manufacturer": {"@id": PAT["@id"]}}, NAME, "doesn't confirm that"),
    ({**ORG, "parentOrganization": {"@id": SOUTH["@id"]}}, NAME, "doesn't confirm that"),
    (ORG, "Example Pump Service won Best Pump Shop 2025.", 'visible text says "2025"'),
    ({**ORG, "legalName": "Example Pump Service, Inc."}, NAME + " <!-- Example Pump Service, Inc. -->", "not in the visible text"),
    ({"@context": "https://schema.org", "@graph": []}, "", "markup is empty"),
    ({"@context": "https://schema.org"}, "", "markup is empty"),
    ({"@type": "WebPage", "url": "https://example.com/"}, NAME, "doesn't describe anything"),
])
def test_a_draft_with_a_wrong_fact_fails(tmp_path, capsys, markup, visible, says):
    code, said = draft_result(_draft(tmp_path, json.dumps(markup), visible), FACTS, capsys)
    assert code == 1 and says in said


def test_a_person_is_not_the_founder_in_a_draft_unless_the_fact_file_says_so(tmp_path, capsys):
    markup = json.dumps({"@graph": [{**ORG, "founder": {"@id": PAT["@id"]}}, PAT]})
    folder = _draft(tmp_path, markup, "Pat Example. Example Pump Service.")
    assert draft_result(folder, FACTS, capsys)[0] == 0
    facts = fact_file(tmp_path, lambda d: d["people"][0].update(role="sales manager"))
    code, said = draft_result(folder, facts, capsys)
    assert code == 1 and '"founder" of Example Pump Service' in said


def test_the_file_people_paste_is_checked(tmp_path, capsys):
    _, _, folder = page(tmp_path, FACTS, "/")
    snippet = folder / "snippet.html"
    snippet.write_text(snippet.read_text(encoding="utf-8").replace("Example Pumps", "Best Pumps"), encoding="utf-8")
    code, said = draft_result(folder, FACTS, capsys)
    assert code == 1 and "snippet.html doesn't hold the same markup" in said


def test_reworded_sentences_are_listed_for_a_person(tmp_path, capsys):
    """Code can't tell whether new words are true, so it says so instead of only "Draft OK"."""
    _, visible, folder = page(tmp_path, FACTS, "/locations/northtown/")
    new = "<h2>Visit us</h2>\n\n1. " + visible + " We are the friendliest shop in town."
    (folder / "visible.md").write_text(new, encoding="utf-8")
    code, said = draft_result(folder, FACTS, capsys)
    assert code == 0 and "A person must read these" in said and "friendliest shop" in said
    assert "The phone number is" not in said


@pytest.mark.parametrize("description", [
    'description: >\n    Example Pump Service repairs\n    industrial pumps.\n',
    "description: 'Example Pump Service is the town''s pump shop.'\n",
])
def test_the_tools_own_page_passes_its_own_check(tmp_path, capsys, description):
    facts = fact_file(tmp_path, old='description: "Example Pump Service repairs industrial pumps."\n', new=description)
    _, _, folder = page(tmp_path, facts, "/")
    assert (folder / "snippet.html").read_text(encoding="utf-8").count("</script>") == 1
    assert draft_result(folder, facts, capsys) == (0, "Draft OK\n")


def test_a_zip_code_keeps_its_first_zero(tmp_path):
    facts = fact_file(tmp_path, old='postal_code: "00000"', new="postal_code: 02134")
    graph, visible, _ = page(tmp_path, facts, "/locations/northtown/")
    assert graph[0]["address"]["postalCode"] == "02134" and "EX 02134" in visible


# 3. The parity line is a real comparison.

def test_a_page_whose_text_misses_a_fact_is_not_written(tmp_path, capsys, monkeypatch):
    from ai_search_schema_markup_checker import build as build_mod
    real = build_mod.page_text
    monkeypatch.setattr(build_mod, "page_text", lambda *a: real(*a).replace("+1-555-0100", ""))
    assert build(tmp_path, "/locations/northtown/", "north") == 2
    assert '"+1-555-0100" is missing from the visible text' in capsys.readouterr().err
    assert not (tmp_path / "north").exists()


# 4. A service, product or article page describes that thing.

@pytest.mark.parametrize("group, kind, link", [
    ("services", "Service", "provider"), ("products", "Product", None), ("articles", "Article", "publisher")])
def test_the_page_describes_its_own_subject(tmp_path, capsys, group, kind, link):
    row = {"name": "Pump guide", "home_url": "/guide/", "description": "All about pumps.", "source": "owner",
           "status": "confirmed"}
    facts = fact_file(tmp_path, lambda d: d.update({group: [row]}))
    [node], visible, folder = page(tmp_path, facts, "/guide/")
    assert node["@type"] == kind and node["url"] == "https://example.com/guide/"
    assert node["headline" if kind == "Article" else "name"] == "Pump guide"
    assert "Pump guide" in visible and "All about pumps." in visible
    assert link is None or node[link]["name"] == "Example Pump Service"
    assert draft_result(folder, facts, capsys) == (0, "Draft OK\n")


# 5. Unsure facts stay out.

def test_a_location_marked_unsure_gets_no_sentence(tmp_path, capsys):
    facts = fact_file(tmp_path, lambda d: d["locations"][0].update(status="unsure"))
    graph, visible, folder = page(tmp_path, facts, "/locations/northtown/")
    assert graph == [] and visible == ""
    assert "Nothing to publish" in capsys.readouterr().out
    assert "Example Pump Service Northtown is marked unsure" in (folder / "parity.md").read_text(encoding="utf-8")


def test_an_unsure_organization_is_not_named_on_other_pages(tmp_path):
    facts = fact_file(tmp_path, lambda d: d["organization"].update(status="unsure"))
    [node], visible, _ = page(tmp_path, facts, "/locations/northtown/")
    assert "parentOrganization" not in node and "a location of" not in visible


def test_a_misspelled_unsure_field_is_refused(tmp_path, capsys):
    facts = fact_file(tmp_path, old="unsure: [telephone]", new="unsure: [phone]")
    assert main(["build", "--facts", str(facts), "--page", "/locations/southtown/", "--out", str(tmp_path / "s")]) == 2
    assert "Did you mean `telephone`?" in capsys.readouterr().err
    assert not (tmp_path / "s").exists()


def test_every_unsure_field_is_reported(tmp_path, capsys):
    held = ["alternate_names", "same_as", "not_to_be_confused_with"]
    facts = fact_file(tmp_path, lambda d: d["organization"].update(unsure=held))
    [node], _, folder = page(tmp_path, facts, "/")
    assert "Left out as unsure: 3." in capsys.readouterr().out
    assert not {"alternateName", "sameAs", "disambiguatingDescription"} & set(node)
    assert all(f"- {field}" in (folder / "parity.md").read_text(encoding="utf-8") for field in held)
