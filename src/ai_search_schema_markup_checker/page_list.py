"""Check a chosen list of pages, one at a time. Nothing outside the list is ever added to it."""

from __future__ import annotations

import re
import textwrap
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable
from urllib.parse import unquote, urlsplit

from .context import site_key
from .csv_reader import ListError, Row
from .fetch import Fetcher, Page
from .model import Finding, Result
from .reachable import maybe_blocked
from .report import PROMISE
from .same_company import compare

PAUSE = 1.0  # seconds between two requests
GIVE_UP_AFTER = 3  # pages in a row that the site refuses or fails to answer
ON_SCREEN = 20  # rows of each list; the saved summary has them all
SHOWN_MESSAGES = 3
REPORTS = Path("check-reports")
SEVERITIES = ("error", "warning", "by hand")

CHECKED, NOT_CHECKED, SAME_PAGE = "checked", "not checked", "same page"


# --- which pages ---

@dataclass
class Plan:
    site: str
    urls: list[str]
    notes: list[str] = field(default_factory=list)


def plan(rows: list[Row], site: str = "", section: str = "") -> Plan:
    """The pages to check, or a ListError that says what to change."""
    origin = _origin(site) if site else ""
    urls, problems = [], []
    for row in rows:
        if row.url.startswith("/") and not row.url.startswith("//"):
            if not origin:
                raise ListError(f"The list has paths without a website, such as {row.url} (line {row.line}). "
                                "Add the website's address with --site, for example --site https://your-site.example")
            urls.append((row.line, origin + row.url))
        elif _host(row.url):
            urls.append((row.line, row.url))
        else:
            problems.append(f'Line {row.line}: "{row.url}" isn\'t a page address. Start it with https:// or with /.')
    if problems:
        more = f"\n  and {len(problems) - 5} more" if len(problems) > 5 else ""
        raise ListError("The list needs fixing:\n  " + "\n  ".join(problems[:5]) + more)

    lines: dict[str, list[int]] = defaultdict(list)
    for line, url in urls:
        lines[site_key(url)].append(line)
    if origin and site_key(origin) not in lines:
        raise ListError(f"The pages in the list are on {', '.join(lines)}, not on {site_key(origin)}, the address given with --site.")
    if len(lines) > 1:
        found = "; ".join(f"{host} ({_pages(len(at))}, first on line {at[0]})" for host, at in lines.items())
        raise ListError(f"The list mixes websites: {found}. Check one website at a time.")

    notes, chosen = [], {}
    wanted = _parts(urlsplit(section).path)
    for line, url in urls:
        if _parts(urlsplit(url).path)[:len(wanted)] != wanted:
            continue
        key = (urlsplit(url).path or "/", urlsplit(url).query)
        if key in chosen:
            notes.append(f"Line {line} repeats {_path(url)}, so it was skipped.")
        else:
            chosen[key] = url.split("#")[0]
    if not chosen:
        raise ListError(f"No page in the list is under {section}. Nothing was checked.")
    return Plan(next(iter(lines)), list(chosen.values()), notes)


def _origin(site: str) -> str:
    site = site if "://" in site else "https://" + site
    if not _host(site):
        raise ListError(f'--site "{site}" isn\'t a website address. Write it like https://your-site.example')
    parts = urlsplit(site)
    return f"{parts.scheme}://{parts.netloc}"


def _host(url: str) -> str:
    try:
        parts = urlsplit(url)
        return parts.hostname or "" if parts.scheme.lower() in ("http", "https") else ""
    except ValueError:
        return ""


def _parts(path: str) -> list[str]:
    return [unquote(part) for part in path.split("/") if part]


def _path(url: str) -> str:
    parts = urlsplit(url)
    return (parts.path or "/") + (f"?{parts.query}" if parts.query else "")


# --- the run ---

class PoliteFetcher:
    """One request at a time with a pause between them. What pages share, such as robots.txt, is fetched once."""

    def __init__(self, fetcher: Fetcher, pause: float = PAUSE) -> None:
        self._fetcher, self._pause = fetcher, pause
        self._kept: dict[str, Page] = {}
        self._last: float | None = None

    def get(self, url: str) -> Page:
        if url not in self._kept:
            if self._last is not None:
                time.sleep(max(0.0, self._pause - (time.monotonic() - self._last)))
            try:
                self._kept[url] = self._fetcher.get(url)
            finally:
                self._last = time.monotonic()
        return self._kept[url]

    def forget(self, url: str) -> None:
        """So a long list doesn't hold every page in memory."""
        self._kept.pop(url, None)


@dataclass
class Outcome:
    url: str
    state: str
    reason: str = ""
    result: Result | None = None
    report: str = ""  # file name of the full report


@dataclass
class Run:
    plan: Plan
    folder: Path
    outcomes: list[Outcome] = field(default_factory=list)
    stopped: str = ""

    def having(self, state: str) -> list[Outcome]:
        return [o for o in self.outcomes if o.state == state]

    def same_company(self) -> tuple[list[Finding], str]:
        """Whether the checked pages describe the same company the same way."""
        return compare({_path(o.url): o.result.companies for o in self.having(CHECKED)})


def new_folder(site: str, wanted: str | None) -> Path:
    """A folder that didn't exist before, so no earlier report can be overwritten."""
    if wanted:
        folder = Path(wanted)
        if folder.exists():
            raise ListError(f"{folder} already exists, and earlier reports are never overwritten. Choose another name.")
        folder.mkdir(parents=True)
        return folder
    base = f"{datetime.now():%Y-%m-%d-%H%M}-{site.replace(':', '-')}"
    REPORTS.mkdir(parents=True, exist_ok=True)
    for n in range(1, 1000):
        folder = REPORTS / (base if n == 1 else f"{base}-{n}")
        try:
            folder.mkdir()
            return folder
        except FileExistsError:
            continue
    raise ListError(f"Couldn't make a new folder in {REPORTS}.")


def run(todo: Plan, folder: Path, fetcher: PoliteFetcher, check_page: Callable[[str], Result],
        save: Callable[[Result, Path], str], say: Callable[[str], None]) -> Run:
    """Check each page and save its report straight away, so stopping early loses nothing."""
    done = Run(todo, folder)
    opened: dict[tuple, str] = {}  # the address a page ended up at -> the listed page that got there first
    in_a_row = 0
    for n, url in enumerate(todo.urls, start=1):
        try:
            outcome, struggling = _one(url, fetcher, check_page, opened)
            if outcome.result:
                try:
                    outcome.report = save(outcome.result, folder / f"{n:03d}-{_slug(url)}")
                except OSError:  # a full disk would fail on every page after this one too
                    raise
                except Exception as exc:
                    outcome = Outcome(url, NOT_CHECKED, f"its report couldn't be written ({type(exc).__name__})")
        except KeyboardInterrupt:
            done.stopped = "You stopped the run."
            break
        finally:
            fetcher.forget(url)
        done.outcomes.append(outcome)
        say(f"  {n} of {len(todo.urls)}  {_path(url)}  {_progress(outcome)}")
        in_a_row = in_a_row + 1 if struggling else 0
        if in_a_row == GIVE_UP_AFTER and n < len(todo.urls):
            done.stopped = (f"The site refused or didn't answer {GIVE_UP_AFTER} pages in a row, so the run stopped early to leave it alone. "
                            "A firewall may be blocking this tool only. Ask your web host, or try again later.")
            break
    if done.stopped:
        say(f"Stopped early. {done.stopped}")
    done.outcomes += [Outcome(url, NOT_CHECKED, "not tried, because the run stopped early") for url in todo.urls[len(done.outcomes):]]
    return done


def _one(url: str, fetcher: PoliteFetcher, check_page, opened: dict) -> tuple[Outcome, bool]:
    """The outcome for one page, and whether the site is refusing or failing to answer."""
    try:
        page = fetcher.get(url)
        if page.ok and site_key(page.url) != site_key(url):
            return Outcome(url, NOT_CHECKED, f"it sends visitors to another website ({site_key(page.url)})"), False
        final = (urlsplit(page.url).path or "/", urlsplit(page.url).query)
        if page.ok and final in opened:
            return Outcome(url, SAME_PAGE, f"it opens the same page as {_path(opened[final])}"), False
        result = check_page(url)
    except Exception as exc:  # one strange page must not end a long run
        return Outcome(url, NOT_CHECKED, f"this tool failed on it ({type(exc).__name__}: {exc})"), False
    if maybe_blocked(page):
        return Outcome(url, NOT_CHECKED, f"the site refused this tool (HTTP {page.status})", result), True
    if page.error:
        return Outcome(url, NOT_CHECKED, f"it didn't answer ({page.error})", result), True
    if not page.ok:
        return Outcome(url, NOT_CHECKED, f"it doesn't open (HTTP {page.status})", result), page.status >= 500
    if "html" not in page.content_type.lower():
        return Outcome(url, NOT_CHECKED, f"it isn't a web page ({page.content_type or 'no type given'})", result), False
    opened[final] = url
    return Outcome(url, CHECKED, result=result), False


def _slug(url: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", _path(url).lower()).strip("-")[:60].strip("-") or "home"


def _progress(o: Outcome) -> str:
    if o.state == CHECKED:
        return f"{_count(_own(o, 'error'), 'error')}, {_count(_own(o, 'warning'), 'warning')}"
    return f"{o.state}: {o.reason}"


def _own(o: Outcome, severity: str) -> int:
    """The page's own problems. What is true of the whole site is said once, not counted on every page."""
    return sum(f.severity == severity and not f.whole_site for c in o.result.checks if c.level is not None for f in c.findings)


# --- the summary ---

def summary(done: Run, chosen: str, limit: int | None = None) -> str:
    """`chosen` says where the pages came from. `limit` shortens each list for the screen."""
    checked, missed, same = done.having(CHECKED), done.having(NOT_CHECKED), done.having(SAME_PAGE)
    counts = [f"{len(checked)} checked", f"{len(missed)} not checked"] + ([f"{len(same)} the same as another page"] if same else [])
    lines = [
        f"AI Search Schema Markup Checker check: {_pages(len(done.outcomes))} on {done.plan.site}",
        PROMISE,
        "",
        f"Pages from {chosen}: {', '.join(counts)}.",
        f"Checked {datetime.now().astimezone():%Y-%m-%d %H:%M %Z}. Full report for each page: {done.folder}",
        *_wrap("There is no score for the whole site, because one number would hide which pages need work."),
    ]
    if done.stopped:
        lines += _wrap(f"STOPPED EARLY: {done.stopped}")
    notes = done.plan.notes + [f"{_path(o.url)} was skipped, because {o.reason}." for o in same]
    lines += _some([line for note in notes for line in _wrap(f"Note: {note}")], limit, "notes")

    shared = dict.fromkeys(f"{f.severity}: {f.message}" for o in done.outcomes if o.result for c in o.result.checks for f in c.findings if f.whole_site)
    if shared:
        lines += ["", "ABOUT THE WHOLE SITE (not counted again below, but repeated in each page's report)"]
        lines += [line for text in shared for line in _wrap(f"- {text}", "  ")]

    if len(checked) > 1:
        found, compared = done.same_company()
        lines += ["", "THE SAME COMPANY ON EVERY PAGE", *_wrap(compared, "  ")]
        lines += [line for f in sorted(found, key=lambda f: SEVERITIES.index(f.severity)) for line in _wrap(f"- {f.severity}: {f.message}", "  ")]
        if not found and compared.startswith("Compared"):
            lines += _wrap("No differences found in the @id, name, phone number, email address, street address or founding year.", "  ")

    lines += ["", "PAGES WITH THE MOST ERRORS FIRST"]
    ranked = sorted(checked, key=lambda o: (-_own(o, "error"), -_own(o, "warning")))
    rows = [f"  {_own(o, 'error'):>6}  {_own(o, 'warning'):>8}  {o.result.hand_count:>7}  {_path(o.url)}  ({o.report})" for o in ranked]
    lines += ["  Errors  Warnings  By hand  Page (report)", *_some(rows, limit, "pages")] if rows else ["  No page could be checked."]

    lines += ["", "PROBLEMS THAT REPEAT ACROSS PAGES"]
    lines += _repeats(checked) or ["  None."]

    lines += ["", "PAGES NOT CHECKED"]
    lines += _some([f"  {_path(o.url)}: {o.reason}" + (f"  ({o.report})" if o.report else "") for o in missed], limit, "pages") or ["  None."]
    if missed:
        lines.append("  These pages didn't pass. Nothing is known about their labels.")
    lines += ["", *_wrap("This covers only the pages above. The check can't see whether the facts are true, whether your host blocks AI "
                         "crawlers, words inside pictures, or text hidden by a style sheet.")]
    return "\n".join(lines).encode("utf-8", "replace").decode("utf-8")  # broken characters from a page can't be printed


def _repeats(checked: list[Outcome]) -> list[str]:
    """Problems on two or more pages: how many pages fail each check, then the exact messages they share."""
    pages: dict[tuple[str, str], list[Outcome]] = defaultdict(list)
    messages: dict[tuple[str, str], Counter] = defaultdict(Counter)
    for outcome in checked:
        for check in outcome.result.checks:
            for severity in SEVERITIES if check.level is not None else ():
                found = {f.message for f in check.findings if f.severity == severity and not f.whole_site}
                if found:
                    pages[severity, check.title].append(outcome)
                    messages[severity, check.title].update(sorted(found))
    out = []
    for key in sorted(pages, key=lambda k: (SEVERITIES.index(k[0]), -len(pages[k]))):
        severity, title = key
        if len(pages[key]) < 2:
            continue
        out.append(f"  {len(pages[key])} of {len(checked)} pages, {severity}: {title}")
        shared = [(m, n) for m, n in messages[key].most_common() if n > 1]
        for message, n in shared[:SHOWN_MESSAGES]:
            out += _wrap(f"- {n} of {len(checked)}: {message}", "      ")
        if len(shared) > SHOWN_MESSAGES:
            out.append(f"      - and {len(shared) - SHOWN_MESSAGES} more that repeat")
        if not shared:
            out.append(f"      - The details differ on each page. See the reports, starting with {pages[key][0].report}")
    return out


def _some(rows: list[str], limit: int | None, what: str) -> list[str]:
    if limit is None or len(rows) <= limit:
        return rows
    return rows[:limit] + [f"  ... and {len(rows) - limit} more {what}, listed in summary.txt"]


def _wrap(text: str, indent: str = "") -> list[str]:
    return textwrap.wrap(text, 110, initial_indent=indent, subsequent_indent=indent + "  " if indent else "",
                         break_long_words=False, break_on_hyphens=False)


def _count(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def _pages(n: int) -> str:
    return _count(n, "page")
