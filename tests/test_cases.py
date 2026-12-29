"""The hard-case library is valid, broken copies are rejected, and the pages match the catalog."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from ai_search_schema_markup_checker import cases

ROOT = Path(__file__).parent.parent
CATALOG = ROOT / "catalog"
LIBRARY = cases.load(CATALOG / "cases.yaml")


def run_checker(folder: Path):
    return subprocess.run([sys.executable, str(folder / "validate_cases.py")], capture_output=True, text=True)


@pytest.fixture
def check_changed(tmp_path):
    """Run the checker on a temporary copy of the catalog after `change` edits one of its files."""
    def check(change, file="cases.yaml", key="cases"):
        folder = shutil.copytree(CATALOG, tmp_path / "catalog")
        data = yaml.safe_load((folder / file).read_text(encoding="utf-8"))
        change(data[key])
        (folder / file).write_text(yaml.safe_dump(data), encoding="utf-8")
        return run_checker(folder)
    return check


def test_library_is_valid():
    result = run_checker(CATALOG)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.splitlines() == [
        "Cases OK: 9 cases, 51 property uses checked",
        "Page types OK: 9 page types, 17 schema.org types checked",
    ]


def test_unbroken_copy_passes(check_changed):
    assert check_changed(lambda library: None).returncode == 0


def set_status(library):
    library[0]["tested"]["status"] = "proven"


@pytest.mark.parametrize("change, reason", [
    (lambda library: library[0]["uses"][0]["properties"].append("headquarters"),
     "similar-names: unknown property 'headquarters'"),
    (lambda library: library[7]["uses"][0]["properties"].append("worksFor"),
     "questions-inside-articles: property 'worksFor' is not used on 'Article' or a parent type"),
    (lambda library: library[0]["uses"][0].update(type="Megacorp"), "similar-names: unknown type 'Megacorp'"),
    (lambda library: library.pop(), "expected 9 cases, found 8"),
    (lambda library: library[1].update(id=library[0]["id"]), "a case id repeats"),
    (set_status, "similar-names: tested status 'proven' is not allowed"),
])
def test_broken_library_is_rejected(check_changed, change, reason):
    result = check_changed(change)
    assert result.returncode == 1 and "Cases OK" not in result.stdout
    assert f"ERROR: {reason}" in result.stdout
    assert result.stderr == ""


def test_unknown_page_type_term_is_rejected(check_changed):
    result = check_changed(lambda rows: rows[0]["use"].append("Homepage"), "page-types.yaml", "page_types")
    assert result.returncode == 1
    assert "ERROR: page type home: unknown type 'Homepage'" in result.stdout


def test_there_is_one_page_per_case():
    assert sorted(ROOT.glob("cases/*/case.md")) == [cases.page_path(case, ROOT / "cases") for case in LIBRARY]


@pytest.mark.parametrize("case", LIBRARY, ids=lambda case: case["id"])
def test_page_matches_the_catalog(case):
    page = cases.page_path(case, ROOT / "cases").read_text(encoding="utf-8")
    assert page == cases.render(case), "run: python3 -m ai_search_schema_markup_checker.cases"
    for field in ("name", "the_case", "pattern", "visible_sentence_says", "sentence_template", "cannot_say"):
        assert case[field] in page
    assert f"\nTested: {case['tested']['status']}\n" in page and case["tested"]["evidence"] in page
    for text in case["sources"] + [term for use in case["uses"] for term in (use["type"], *use["properties"])]:
        assert text in page


def test_readme_lists_every_case_with_its_status():
    rows = [[cell.strip() for cell in line.strip("|").split("|")]
            for line in (ROOT / "cases/README.md").read_text(encoding="utf-8").splitlines()
            if line.startswith("| ") and line.split("|")[1].strip().isdigit()]
    assert [(row[0], row[2], row[3]) for row in rows] == [
        (str(case["number"]), case["name"], case["tested"]["status"]) for case in LIBRARY]
    for row, case in zip(rows, LIBRARY):
        assert row[1] == f"[{case['id']}]({cases.page_path(case, '').as_posix()})"


def test_write_pages(tmp_path):
    written = cases.write_pages(LIBRARY, tmp_path)
    assert [path.read_text(encoding="utf-8") for path in written] == [cases.render(case) for case in LIBRARY]
