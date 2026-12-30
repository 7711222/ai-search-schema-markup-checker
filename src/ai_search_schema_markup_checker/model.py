"""Results: a check holds findings; the level is worked out from the checks."""

from __future__ import annotations

from dataclasses import dataclass, field

LEVEL_NAMES = {0: "Reachable", 1: "Described", 2: "Identified"}
MAX_LEVEL = max(LEVEL_NAMES)
SAME, DIFFERENT, MISSING, HAND = "same", "DIFFERENT", "MISSING", "check by hand"


@dataclass
class Finding:
    severity: str  # "error", "warning", "by hand" (the tool can't tell) or "info"
    message: str
    whole_site: bool = False  # true of every page, so a run over many pages says it once


@dataclass
class Fact:
    """One fact, as the labels give it and as the page shows it."""
    name: str
    labels: str
    page: str
    result: str  # SAME, DIFFERENT, MISSING or HAND


@dataclass
class Check:
    id: str
    level: int | None  # None = informational, never affects the level
    title: str
    why: str
    sources: list[str]
    findings: list[Finding] = field(default_factory=list)
    summary: str = ""
    fix: str = ""  # what to do about it, for someone who doesn't write code
    facts: list[Fact] = field(default_factory=list)
    skipped: str = ""  # why nothing here could be checked
    not_checked: str = ""  # the part that couldn't be checked, when the rest was

    def error(self, message: str, whole_site: bool = False) -> None:
        self.findings.append(Finding("error", message, whole_site))

    def warning(self, message: str, whole_site: bool = False) -> None:
        self.findings.append(Finding("warning", message, whole_site))

    def info(self, message: str) -> None:
        self.findings.append(Finding("info", message))

    def by_hand(self, message: str) -> None:
        self.findings.append(Finding("by hand", message))

    @property
    def errors(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "error"]

    @property
    def warnings(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "warning"]

    @property
    def hand_checks(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "by hand"]

    @property
    def status(self) -> str:
        if self.level is None:
            return "info"
        if self.errors:
            return "fail"
        if self.skipped:
            return "skip"
        if self.warnings:
            return "warn"
        if self.hand_checks:
            return "hand"
        return "pass"

    @property
    def score(self) -> int | None:
        """0-10. A simple count: 3 points off per error, 1 per warning.

        The score counts errors. It is not a prediction of citations, rankings or traffic.
        """
        if self.level is None or self.skipped:
            return None
        return max(0, 10 - 3 * len(self.errors) - len(self.warnings))


@dataclass
class Result:
    url: str
    final_url: str
    checked_at: str
    tool_version: str
    vocab_version: str
    checks: list[Check]
    offline: bool = False  # read from a saved file
    notes: list[str] = field(default_factory=list)  # about the whole run
    companies: list = field(default_factory=list, repr=False)  # this page's company entries, to compare with other pages

    def level_reached(self) -> int:
        """Levels are cumulative: level N needs every check at levels 0..N to have run with no errors.

        Returns -1 when level 0 is not met. See `level_known` for when that means "can't say".
        """
        reached = -1
        for level in range(MAX_LEVEL + 1):
            scoped = [c for c in self.checks if c.level is not None and c.level <= level]
            if any(c.errors or c.skipped for c in scoped):
                break
            if not any(c.level == level for c in self.checks):
                break
            reached = level
        return reached

    @property
    def level_known(self) -> bool:
        """False when a check that couldn't run, not an error, is what stopped the count."""
        scoped = [c for c in self.checks if c.level is not None and c.level <= self.level_reached() + 1]
        return any(c.errors for c in scoped) or not any(c.skipped for c in scoped)

    @property
    def hand_count(self) -> int:
        return sum(len(c.hand_checks) for c in self.checks if c.level is not None)

    @property
    def error_count(self) -> int:
        return sum(len(c.errors) for c in self.checks if c.level is not None)

    @property
    def warning_count(self) -> int:
        return sum(len(c.warnings) for c in self.checks if c.level is not None)
