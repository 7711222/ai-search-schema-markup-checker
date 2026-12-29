"""The page commands work once installed, outside this repository. No network: the wheel's files are copied."""

import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).parent.parent


def test_the_page_commands_work_outside_the_repo(tmp_path):
    wheel = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["hatch"]["build"]["targets"]["wheel"]
    site, work = tmp_path / "site", tmp_path / "work"
    work.mkdir()
    shutil.copytree(ROOT / "src" / "ai_search_schema_markup_checker", site / "ai_search_schema_markup_checker",
                    ignore=shutil.ignore_patterns("__pycache__"))
    for source, target in wheel["force-include"].items():
        shutil.copy(ROOT / source, site / target)
    for name in ("facts.example.yaml", "urls.example.csv"):
        shutil.copy(ROOT / "examples" / name, work / name)

    def proof(*args):
        code = f"import sys; sys.path.insert(0, {str(site)!r}); from ai_search_schema_markup_checker.cli import main; sys.exit(main(sys.argv[1:]))"
        return subprocess.run([sys.executable, "-c", code, *args], cwd=work, capture_output=True, text=True)

    plan = proof("bible", "--urls", "urls.example.csv", "--facts", "facts.example.yaml", "--out", "plan")
    assert plan.returncode == 0 and "Plan written: 8 pages" in plan.stdout, plan.stderr
    page = proof("build", "--facts", "facts.example.yaml", "--page", "/locations/northtown/", "--out", "north",
                 "--plan", "plan/schema-plan.yaml")
    assert page.returncode == 0, page.stderr
    draft = proof("check-draft", "--dir", "north", "--facts", "facts.example.yaml")
    assert (draft.returncode, draft.stdout) == (0, "Draft OK\n"), draft.stderr
