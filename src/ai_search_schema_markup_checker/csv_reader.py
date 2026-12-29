"""Read the page list: a CSV file with the columns url, parent_url, page_type and keyword."""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from pathlib import Path

from .safety import unsafe_fact

COLUMNS = ("url", "parent_url", "page_type", "keyword")


class ListError(Exception):
    """The list can't be used. The message is written for the person who made it."""


@dataclass(frozen=True)
class Row:
    line: int  # where the row ends in the file, so a problem can be found
    url: str
    parent_url: str = ""
    page_type: str = ""
    keyword: str = ""


def read_pages(path: str | Path, required: tuple[str, ...] = ("url",)) -> list[Row]:
    """Every row with something in it, in order. Repeated pages are kept: the caller decides what they mean."""
    try:
        raw = Path(path).read_bytes()
    except OSError as exc:
        raise ListError(f"Couldn't read {path}: {exc.strerror}.") from exc
    if raw.startswith(b"PK\x03\x04"):
        raise ListError(f"{path} is an Excel or other packed file. Save the sheet as CSV and use that file.")
    text = _decode(raw)
    first = text.split("\n", 1)[0]
    # Excel separates with ";" in countries that write decimals with a comma.
    mark = next((m for m in ",;\t" if "url" in _names(first.split(m))), ",")
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=mark)
    rows, problems = [], []
    try:
        names = _names(next(reader, []))
        missing = [name for name in required if name not in names]
        if missing:
            raise ListError(f"{path} needs a first line with column names, including: {', '.join(missing)}. "
                            f"The full set is {','.join(COLUMNS)}.")
        for cells in reader:
            cells = [cell.strip() for cell in cells]
            if not any(cells):
                continue
            row = dict(zip(names, cells))
            if any(cells[len(names):]):
                problems.append(f'Line {reader.line_num} has more values than there are columns. Put "quotes" around a value that contains "{mark}".')
            elif unsafe_fact(cells):
                problems.append(f"Line {reader.line_num}: {unsafe_fact(cells)}")
            elif not row.get("url"):
                problems.append(f"Line {reader.line_num} has no url.")
            else:
                rows.append(Row(reader.line_num, **{name: row.get(name, "") for name in COLUMNS}))
    except csv.Error as exc:
        raise ListError(f"{path} isn't a readable CSV file (line {reader.line_num}: {exc}).") from exc
    if problems:
        more = f"\n  and {len(problems) - 5} more" if len(problems) > 5 else ""
        raise ListError(f"{path} needs fixing:\n  " + "\n  ".join(problems[:5]) + more)
    if not rows:
        raise ListError(f"{path} has no pages in it.")
    return rows


def _names(cells: list[str]) -> list[str]:
    return [cell.strip().strip('"').lower() for cell in cells]


def _decode(raw: bytes) -> str:
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")
