"""The site plan: the example files, a quoted comma, a missing column, and no network."""

import shutil
from pathlib import Path

import pytest

from ai_search_schema_markup_checker.cli import main
from ai_search_schema_markup_checker.csv_reader import ListError, read_pages

ROOT = Path(__file__).parent.parent
URLS = ROOT / "examples" / "urls.example.csv"
FACTS = ROOT / "examples" / "facts.example.yaml"


def run(tmp_path, urls=URLS, facts=FACTS, name="plan"):
    return main(["bible", "--urls", str(urls), "--facts", str(facts), "--out", str(tmp_path / name)])


def test_the_example_plan(tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(ROOT)
    monkeypatch.setattr("socket.socket", lambda *_, **__: pytest.fail("the plan used the network"))
    assert run(tmp_path) == 0
    assert capsys.readouterr().out.splitlines() == [
        "Plan written: 8 pages, 5 entities.",
        "Hard cases found: similar-names, person-and-company, several-locations",
        "Open questions for the owner: 1",
    ]
    text = (tmp_path / "plan" / "schema-plan.md").read_text(encoding="utf-8")
    assert "Example Pump Service Southtown: telephone is listed under unsure." in text
    assert "AggregateRating" in text and "The fact file holds no ratings." in text
    assert (tmp_path / "plan" / "schema-plan.yaml").exists()


def test_plan_is_the_same_command(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(ROOT)
    assert main(["plan", "--urls", str(URLS), "--facts", str(FACTS), "--out", str(tmp_path / "plan")]) == 0
    assert "Plan written: 8 pages, 5 entities." in capsys.readouterr().out


def test_a_quoted_comma_is_one_field(tmp_path):
    path = tmp_path / "urls.csv"
    path.write_text('url,parent_url,page_type,keyword\n/,,home,"pumps, valves"\n', encoding="utf-8")
    assert read_pages(path, required=("url", "parent_url", "page_type", "keyword"))[0].keyword == "pumps, valves"


def test_a_missing_column_is_refused(tmp_path):
    path = tmp_path / "urls.csv"
    path.write_text("url,keyword\n/,,\n", encoding="utf-8")
    with pytest.raises(ListError, match="parent_url"):
        read_pages(path, required=("url", "parent_url", "page_type", "keyword"))


def test_a_missing_source_stops_the_plan(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(ROOT)
    facts = tmp_path / "facts.yaml"
    facts.write_text(FACTS.read_text(encoding="utf-8").replace("  source: owner\n  status: confirmed\n\nlocations:",
                                                               "  status: confirmed\n\nlocations:", 1), encoding="utf-8")
    assert run(tmp_path, facts=facts) == 2
    assert "`source` is missing" in capsys.readouterr().err


def test_a_repeated_page_is_refused(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(ROOT)
    urls = tmp_path / "urls.csv"
    urls.write_text(URLS.read_text(encoding="utf-8") + "/,,home,again\n", encoding="utf-8")
    assert run(tmp_path, urls=urls) == 2
    assert "repeats" in capsys.readouterr().err


def test_an_earlier_plan_is_not_overwritten(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(ROOT)
    assert run(tmp_path) == 0
    before = (tmp_path / "plan" / "schema-plan.md").read_text(encoding="utf-8")
    assert run(tmp_path) == 2
    assert "never overwritten" in capsys.readouterr().err
    assert (tmp_path / "plan" / "schema-plan.md").read_text(encoding="utf-8") == before


def test_the_plan_modules_do_not_import_the_network():
    import ai_search_schema_markup_checker.bible as bible
    import ai_search_schema_markup_checker.csv_reader as reader
    import ai_search_schema_markup_checker.facts as facts
    for module in (bible, reader, facts):
        text = Path(module.__file__).read_text(encoding="utf-8")
        for word in ("httpx", "urllib", "requests", "openai", "anthropic"):
            assert word not in text
