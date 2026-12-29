"""The layer catalog is valid, and the real checker script rejects broken copies of it."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

CATALOG = Path(__file__).parent.parent / "catalog"


def run_checker(folder: Path):
    return subprocess.run([sys.executable, str(folder / "validate_catalog.py")], capture_output=True, text=True)


@pytest.fixture
def check_changed(tmp_path):
    """Run the checker on a temporary copy of the catalog after `change` edits its data."""
    def check(change):
        for name in ("validate_catalog.py", "schema.json"):
            shutil.copy(CATALOG / name, tmp_path)
        data = yaml.safe_load((CATALOG / "layers.yaml").read_text(encoding="utf-8"))
        change(data["layers"])
        (tmp_path / "layers.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
        return run_checker(tmp_path)
    return check


def assert_rejected(result, reason):
    assert result.returncode == 1
    assert "Catalog OK" not in result.stdout
    assert reason in result.stdout
    assert result.stderr == ""


def test_catalog_is_valid():
    result = run_checker(CATALOG)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.splitlines()[0] == "Catalog OK: 15 layers"


def test_unbroken_copy_passes(check_changed):
    assert check_changed(lambda layers: None).returncode == 0


def test_fourteen_layers_are_rejected(check_changed):
    assert_rejected(check_changed(lambda layers: layers.pop()), "is too short ['layers']")


def test_duplicate_id_is_rejected(check_changed):
    result = check_changed(lambda layers: layers[1].update(id=layers[0]["id"]))
    assert_rejected(result, "ERROR: duplicate layer id")


@pytest.mark.parametrize("rating, value", [
    ("tested", "proven"),
    ("cited", "always"),
    ("cited", "partly"),  # allowed for `tested`, not for `cited`
])
def test_bad_rating_is_rejected(check_changed, rating, value):
    result = check_changed(lambda layers: layers[0][rating].update(status=value))
    assert_rejected(result, f"ERROR: '{value}' is not one of")
    assert f"['layers', 0, '{rating}', 'status']" in result.stdout
