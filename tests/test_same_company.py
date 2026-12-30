"""Does one site describe its company the same way on every page? Made-up pages only; nothing here goes online."""

import json

import pytest

from ai_search_schema_markup_checker import vocab
from ai_search_schema_markup_checker.context import Context
from ai_search_schema_markup_checker.same_company import compare, entries
from test_page_list import SITE, go, page, part, serve  # noqa: F401

VOCAB = vocab.Vocab.load(vocab.bundled_path())
ORG = {"@type": "RoofingContractor", "@id": f"{SITE}/#organization", "name": "Fernquill Roofing", "url": f"{SITE}/", "telephone": "+1-503-555-0148"}


def site(*nodes):
    """One page per argument: a node, or a list of nodes. None in a node takes that property away."""
    pages = {}
    for n, given in enumerate(nodes):
        graph = [{k: v for k, v in node.items() if v is not None} for node in (given if isinstance(given, list) else [given])]
        html = f'<script type="application/ld+json">{json.dumps({"@context": "https://schema.org", "@graph": graph})}</script>'
        pages[f"/p{n}/"] = entries(Context.from_file(html, f"{SITE}/p{n}/", VOCAB))
    return compare(pages)


def said(*nodes):
    return [(f.severity, f.message) for f in site(*nodes)[0]]


def org(**changes):
    return {**ORG, **changes}


def street(line):
    return {"@type": "PostalAddress", "streetAddress": line}


# --- what must be found ---

@pytest.mark.parametrize("change, plain", [
    ({"name": "Fernquill Roof Repair"}, "name"), ({"telephone": "(503) 555-0199"}, "phone number"),
    ({"email": "other@fernquill.example"}, "email address"), ({"foundingDate": "2004"}, "founding year"),
    ({"legalName": "Fernquill Holdings Inc."}, "legal name"), ({"address": street("9 Birch Ave")}, "street address"),
])
def test_a_different_fact_is_an_error(change, plain):
    full = org(email="hi@fernquill.example", foundingDate="1998", legalName="Fernquill Roofing Inc.", address=street("120 Oak Street"))
    found = said(full, full, {**full, **change})
    assert len(found) == 1 and found[0][0] == "error"
    assert f"disagree on the {plain} of the company" in found[0][1] and "on /p0/, /p1/" in found[0][1] and "on /p2/" in found[0][1]


def test_the_common_version_comes_first():
    message = said(org(name="Odd One"), org(), org())[0][1]
    assert message.index("Fernquill Roofing") < message.index("Odd One")


def test_different_ids_read_as_different_companies():
    found = said(org(), org(**{"@id": f"{SITE}/about/#company"}))
    assert found == [("warning", found[0][1])] and "2 different @ids" in found[0][1]


def test_facts_are_compared_even_when_the_ids_differ():
    kinds = [s for s, _ in said(org(), org(**{"@id": f"{SITE}/two#x"}, telephone="503-555-0199"))]
    assert sorted(kinds) == ["error", "warning"]


def test_part_of_an_address_is_another_id_on_every_page():
    found = said(org(**{"@id": "#organization"}), org(**{"@id": "#organization"}))
    assert len(found) == 1 and found[0][0] == "warning" and "Write the full address" in found[0][1]


def test_one_id_with_two_names_is_found_for_a_person_too():
    ada = {"@type": "Person", "@id": f"{SITE}/#ada", "name": "Ada Fern"}
    found = said([org(), ada], [org(), {**ada, "name": "Ada Quill"}])
    assert len(found) == 1 and found[0][0] == "error" and "#ada" in found[0][1]


def test_an_entry_inside_another_one_counts():
    article = {"@type": "Article", "headline": "Roofs", "publisher": org(telephone="503-555-0199")}
    assert [s for s, _ in said(org(), article)] == ["error"]


def test_an_entry_with_no_url_counts_by_its_id():
    short = org(url=None, telephone="503-555-0199")
    assert [s for s, _ in said(org(), short)] == ["error"]
    assert [s for s, _ in said(short, org(url=None))] == ["error"]
    assert "2 of 2" in site(short, org(url=None))[1]


def test_an_entry_with_the_companys_id_counts_whatever_its_url():
    found, note = site(org(), org(url=f"{SITE}/about/", telephone="503-555-0199"))
    assert [f.severity for f in found] == ["error"] and "of the company" in found[0].message and "2 of 2" in note


def test_only_the_company_ending_differs():
    found = said(org(), org(name="Fernquill Roofing LLC"))
    assert found[0][0] == "warning" and "Only the company ending differs" in found[0][1]


# --- what must not be flagged ---

@pytest.mark.parametrize("a, b", [
    ({}, {}),
    ({"telephone": "+1-503-555-0148"}, {"telephone": "(503) 555-0148"}),
    ({"name": "Fern &amp; Quill"}, {"name": "Fern and Quill"}),
    ({"name": "Fernquill Incorporated"}, {"name": "FERNQUILL, Inc."}),
    ({"foundingDate": "1998"}, {"foundingDate": "1998-04-01"}),
    ({"address": street("120 Oak Street")}, {"address": street("120 Oak St.")}),
    ({"email": "Hi@fernquill.example"}, {"email": "mailto:hi@fernquill.example"}),
    ({"telephone": "+1-503-555-0148"}, {"telephone": None}),
    ({"telephone": ["503-555-0148", "503-555-0199"]}, {"telephone": "503-555-0199"}),
    ({"@id": None}, {}),
    ({"@id": "_:b0"}, {"@id": "_:b1"}),
    ({"url": SITE}, {"url": "https://www.fernquill-roofing.example/"}),
])
def test_the_same_thing_in_other_words(a, b):
    assert said(org(**a), org(**b)) == []


def test_a_page_with_both_numbers_ties_them_together():
    assert said(org(telephone="503-555-0148"), org(telephone=["503-555-0148", "503-555-0199"]), org(telephone="503-555-0199")) == []


def test_a_branch_with_its_own_page_is_not_the_company():
    branch = org(**{"@id": f"{SITE}/north/#branch"}, name="Fernquill North", url=f"{SITE}/north/", telephone="503-555-0111")
    assert said(org(), [org(), branch]) == []


def test_a_branch_that_names_its_parent_is_not_the_company():
    branch = org(**{"@id": f"{SITE}/north/#b"}, name="Fernquill North", telephone="503-555-0111", parentOrganization={"@id": ORG["@id"]})
    assert said(org(), [org(), branch]) == []


def test_branches_that_use_the_home_page_are_left_to_a_person():
    a = org(**{"@id": f"{SITE}/#north"}, name="Fernquill North", address=street("1 Oak St"))
    b = org(**{"@id": f"{SITE}/#south"}, name="Fernquill South", address=street("9 Elm St"))
    assert [s for s, _ in said(a, b)] == ["by hand"]


def test_a_person_and_a_company_may_share_a_name():
    ada = {"@type": "Person", "@id": f"{SITE}/#person", "name": "Fernquill Roofing", "url": f"{SITE}/", "telephone": "503-555-0100"}
    assert said([org(), ada], [ada, org()]) == []
    assert said(org(), [org(), ada]) == []
    assert said(org(), {**ada, "name": "Ada Fern"}) == []


def test_a_branch_with_no_url_is_not_the_company():
    branch = org(**{"@id": f"{SITE}/north/#branch"}, name="Fernquill North", url=None, telephone="503-555-0111")
    assert said(org(), [org(), branch]) == []


def test_other_companies_are_not_this_one():
    other = {"@type": "Organization", "name": "Birch Supply", "url": "https://birch.example/", "telephone": "503-555-0177"}
    assert said(org(), [org(), other]) == []


def test_two_entries_on_every_page_alike_are_left_to_the_page_check():
    both = [org(), org(**{"@id": f"{SITE}/#local"}, telephone="503-555-0199")]
    assert said(both, both) == []


# --- what it says about itself ---

def test_it_says_when_nothing_was_compared():
    found, note = site(org(), {"@type": "WebPage", "name": "About"})
    assert not found and note.startswith("The company was not compared. 1 of 2")


def test_it_names_the_pages_with_no_entry():
    note = site(org(), org(), {"@type": "WebPage", "name": "About"})[1]
    assert "on 2 of 3" in note and "/p2/" in note


# --- in the command ---

def test_the_summary_shows_it_and_the_exit_code_counts_it(serve, capsys, tmp_path):  # noqa: F811
    serve({"/": page(), "/a/": page(), "/b/": page(body="Fernquill Roofing. Call (503) 555-0199.", telephone="503-555-0199")})
    assert go() == 1
    out = capsys.readouterr().out
    assert "disagree on the phone number" in part(out, "THE SAME COMPANY ON EVERY PAGE")
    saved = next(tmp_path.glob("check-reports/*/summary.txt")).read_text()
    assert "disagree on the phone number" in saved


def test_pages_that_agree_pass(serve, capsys):  # noqa: F811
    serve({"/": page(), "/a/": page()})
    assert go() == 0
    assert "No differences found" in part(capsys.readouterr().out, "THE SAME COMPANY ON EVERY PAGE")


def test_one_page_has_nothing_to_compare(serve, capsys):  # noqa: F811
    serve({"/": page()})
    go()
    assert "THE SAME COMPANY" not in capsys.readouterr().out


def test_the_json_report_of_a_page_did_not_change(serve, tmp_path):  # noqa: F811
    serve({"/": page(), "/a/": page()})
    go("--format", "json")
    assert "companies" not in json.loads(next(tmp_path.glob("check-reports/*/*.json")).read_text())
