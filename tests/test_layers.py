"""Layer pages match the catalog, and the spec and sample report stay in step with the rules."""

import shutil
from pathlib import Path

import pytest
import yaml

from ai_search_schema_markup_checker import compare, layers, report

ROOT = Path(__file__).parent.parent
CATALOG = layers.load(ROOT / "catalog" / "layers.yaml")
LIBRARY = CATALOG["layers"]
CASES = yaml.safe_load((ROOT / "catalog" / "cases.yaml").read_text(encoding="utf-8"))["cases"]
BANNER = (
    "> **EXAMPLE ONLY. FAKE DATA.** This is the layout `proof compare` writes. "
    "Every number, date and answer is invented. No API was called.\n\n"
)


def test_there_are_fifteen_layer_pages_and_the_candidates_page():
    pages = sorted((ROOT / "layers").glob("*.md"))
    assert len(pages) == 16
    assert (ROOT / "layers" / "candidates.md") in pages
    assert sorted(p for p in pages if p.name != "candidates.md") == [layers.page_path(layer, ROOT / "layers") for layer in LIBRARY]


@pytest.mark.parametrize("layer", LIBRARY, ids=lambda layer: layer["id"])
def test_page_matches_the_catalog(layer):
    page = layers.page_path(layer, ROOT / "layers").read_text(encoding="utf-8")
    assert page == layers.render(layer, CATALOG["last_reviewed"]), "run: python3 -m ai_search_schema_markup_checker.layers"
    assert f"\nCited: {layer['cited']['status']}\n" in page
    assert f"\nTested: {layer['tested']['status']}\n" in page
    for text in (layer["name"], layer["description"], layer["how_to_implement"], layer["how_to_verify"],
                 layer["cited"]["evidence"], layer["tested"]["evidence"], *layer["official_sources"],
                 *layer["cited"]["sources"], *layer["tested"]["sources"]):
        assert text in page
    if layer.get("notes"):
        assert layer["notes"] in page


def test_a_changed_rating_makes_the_page_disagree(tmp_path):
    catalog = yaml.safe_load((ROOT / "catalog" / "layers.yaml").read_text(encoding="utf-8"))
    catalog["layers"][0]["tested"]["status"] = "change found"
    layers.write_pages(CATALOG, tmp_path)
    page = layers.page_path(catalog["layers"][0], tmp_path)
    assert page.read_text(encoding="utf-8") != layers.render(catalog["layers"][0], catalog["last_reviewed"])


def test_write_pages(tmp_path):
    written = layers.write_pages(CATALOG, tmp_path)
    assert [path.read_text(encoding="utf-8") for path in written] == [
        layers.render(layer, CATALOG["last_reviewed"]) for layer in LIBRARY]


def test_vocabulary_uses_the_catalog_wording():
    text = (ROOT / "spec" / "vocabulary.md").read_text(encoding="utf-8")
    for case in CASES:
        assert case["visible_sentence_says"] in text
        if case["sentence_template"]:
            assert case["sentence_template"] in text
        for use in case["uses"]:
            assert f"`{use['type']}`" in text
            for prop in use["properties"]:
                assert f"`{prop}`" in text


def test_protocol_agrees_with_the_preregistration_and_the_tool():
    text = (ROOT / "spec" / "test-protocol.md").read_text(encoding="utf-8")
    prereg = (ROOT / "PREREGISTRATION.md").read_text(encoding="utf-8")
    for phrase in ("20 percentage points", "5 runs", "105 calls", "OpenAI, Anthropic (Claude), and Perplexity"):
        assert phrase in prereg
    for phrase in ("at least 20 points", "less than 10 points", "within 10 points", "21 days", "5 runs", "105 calls"):
        assert phrase in text
    for reading in ("Several expected facts.", "Mentions.", "Exact wording.", "Citations.", "No search ran."):
        assert reading in text
    order = ", ".join(f"`{name}`" for name in compare.ORDER[:-2])
    assert f"{order}, then `{compare.ORDER[-2]}` or `{compare.ORDER[-1]}`" in text
    assert "one changed control answer is enough" in text
    assert "1 of 10, which is 10 points" in text
    assert report.API_VS_APP in text


def test_sample_report_is_the_real_layout(tmp_path):
    folder = tmp_path / "round-1"
    shutil.copytree(ROOT / "tests" / "fixtures" / "compare-change", folder, ignore=shutil.ignore_patterns("report*.md"))
    real = report.comparison_to_markdown(compare.load(folder))
    sample = (ROOT / "examples" / "sample-report.md").read_text(encoding="utf-8")
    assert sample == BANNER + real


def test_contribution_files_name_john_and_no_unpublished_repo():
    files = [
        ROOT / "CONTRIBUTING.md",
        ROOT / "CITATION.cff",
        ROOT / ".github" / "pull_request_template.md",
        ROOT / ".github" / "ISSUE_TEMPLATE" / "propose-layer.yml",
        ROOT / ".github" / "ISSUE_TEMPLATE" / "submit-test-log.yml",
    ]
    found = []
    for path in files:
        text = path.read_text(encoding="utf-8")
        assert "johnstrozier.com" in text or path.name.endswith(".yml")
        assert "github.com/" not in text
        if "REPO-ADDRESS-NOT-PUBLISHED-YET" in text:
            found.append(path.relative_to(ROOT).as_posix())
    assert sorted(found) == ["CITATION.cff", "CONTRIBUTING.md"]
    citation = (ROOT / "CITATION.cff").read_text(encoding="utf-8")
    assert "family-names: Strozier" in citation and "given-names: John" in citation
    assert "https://johnstrozier.com" in (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
