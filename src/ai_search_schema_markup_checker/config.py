"""Load a `prompts.yaml` test plan, check it, and fingerprint it.

Nothing here sends a request, reads a key or loads the settings file, so a dry run can't either.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .safety import SafeLoader
from .settings import PLAN_MODELS, PROVIDERS

ROLES = ("test", "control")
ASK_FIRST = 500  # calls. A bigger run needs --max-calls typed out, so a test plan from someone else can't set the bill
KINDS = ("named", "unnamed")
ID = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")  # ids become part of file names
# These two are filled in between phases, so they must not change the fingerprint.
FILLED_IN_LATER = ("changed_at", "seen_evidence")


class ConfigError(Exception):
    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


@dataclass
class Prompt:
    id: str
    kind: str
    role: str
    text: str
    expected_facts: list[str]
    expected_sources: list[str]


@dataclass
class PromptConfig:
    prompts: list[Prompt]
    providers: list[str]
    runs_per_prompt: int
    max_calls: int
    config_hash: str
    case_id: str = ""
    protocol_version: str = ""
    change: dict = field(default_factory=dict)

    @property
    def planned_calls(self) -> int:
        return len(self.prompts) * len(self.providers) * self.runs_per_prompt


def load(path: str | Path) -> PromptConfig:
    try:
        data = yaml.load(Path(path).read_text(encoding="utf-8"), Loader=SafeLoader)
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f" near line {mark.line + 1}" if mark else ""
        raise ConfigError([f"This isn't valid YAML{where}."]) from exc
    except UnicodeDecodeError as exc:
        raise ConfigError(["This isn't a UTF-8 text file."]) from exc
    return parse(data)


def parse(data) -> PromptConfig:
    if not isinstance(data, dict):
        raise ConfigError(["The file must be a list of settings such as `prompts:` and `providers:`."])
    problems: list[str] = []
    prompts = _prompts(data.get("prompts"), problems)
    providers = _providers(data.get("providers"), problems)
    for name in ("runs_per_prompt", "max_calls"):
        if type(data.get(name)) is not int or data[name] < 1:
            problems.append(f"{name}: must be a whole number, 1 or more.")
    change = data.get("change") or {}
    if not isinstance(change, dict):
        problems.append("change: must hold `description`, `changed_at` and `seen_evidence`.")
    if problems:
        raise ConfigError(problems)
    return PromptConfig(prompts, providers, data["runs_per_prompt"], data["max_calls"], config_hash(data),
                        str(data.get("case_id") or ""), str(data.get("protocol_version") or ""), change)


def config_hash(data: dict) -> str:
    """The same plan always gives the same fingerprint. Comments, spacing and key order don't count."""
    kept = dict(data)
    if isinstance(kept.get("change"), dict):
        kept["change"] = {k: v for k, v in kept["change"].items() if k not in FILLED_IN_LATER}
    text = json.dumps(kept, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _prompts(value, problems: list[str]) -> list[Prompt]:
    if not isinstance(value, list) or not value:
        problems.append("prompts: add at least one prompt.")
        return []
    out: list[Prompt] = []
    seen: set[str] = set()
    for number, item in enumerate(value, 1):
        if not isinstance(item, dict):
            problems.append(f"prompt {number}: must hold id, kind, role, text, expected_facts and expected_sources.")
            continue
        prompt_id = item.get("id")
        where = f"prompt {number} ({prompt_id})" if prompt_id else f"prompt {number}"
        before = len(problems)
        if not isinstance(prompt_id, str) or not ID.fullmatch(prompt_id):
            problems.append(f"{where}: id must use lowercase letters, numbers and hyphens, such as `opening-hours`.")
        elif prompt_id in seen:
            problems.append(f"{where}: this id is used twice.")
        else:
            seen.add(prompt_id)
        for name, allowed in (("kind", KINDS), ("role", ROLES)):
            if item.get(name) not in allowed:
                problems.append(f"{where}: {name} must be {' or '.join(allowed)}.")
        if not isinstance(item.get("text"), str) or not item["text"].strip():
            problems.append(f"{where}: text is empty.")
        for name in ("expected_facts", "expected_sources"):
            entries = item.get(name)
            if not isinstance(entries, list) or not entries:
                problems.append(f"{where}: {name} needs at least one entry.")
            elif not all(isinstance(e, str) and e.strip() for e in entries):
                problems.append(f"{where}: every entry in {name} must be text. Put quotes around numbers and dates.")
        if len(problems) == before:
            out.append(Prompt(prompt_id, item["kind"], item["role"], item["text"],
                              item["expected_facts"], item["expected_sources"]))
    if not any(isinstance(item, dict) and item.get("role") == "test" for item in value):
        problems.append("prompts: add at least one with role: test.")
    if not any(isinstance(item, dict) and item.get("role") == "control" for item in value):
        problems.append("prompts: add at least one with role: control, about a fact the change won't touch. "
                        "Without one, the result can only be inconclusive.")
    return out


def _providers(value, problems: list[str]) -> list[str]:
    if not isinstance(value, list) or not value:
        problems.append(f"providers: list at least one of {', '.join(PROVIDERS)}.")
        return []
    for name in value:
        if name not in PROVIDERS:
            problems.append(f"providers: {name} isn't available. Version 1 uses {', '.join(PROVIDERS)}.")
        elif value.count(name) > 1 and f"providers: {name} is listed twice." not in problems:
            problems.append(f"providers: {name} is listed twice.")
    return value


def planned_text(config: PromptConfig) -> str:
    return (f"Planned calls: {config.planned_calls} "
            f"({len(config.prompts)} prompts x {len(config.providers)} providers x {config.runs_per_prompt} runs)")


def over_limit(config: PromptConfig, max_calls: int | None) -> str:
    """Why this plan may not run, or "". Both limits count: the one in the file and the one on the command line."""
    for limit, name in ((max_calls, "--max-calls"), (config.max_calls, "max_calls in the test plan")):
        if limit is not None and config.planned_calls > limit:
            return f"Planned calls ({config.planned_calls}) exceed {name} ({limit})."
    return too_many(config.planned_calls, max_calls)


def too_many(calls: int, max_calls: int | None) -> str:
    if max_calls is None and calls > ASK_FIRST:
        return f"This run needs {calls:,} calls. To allow more than {ASK_FIRST}, add --max-calls with the most you will pay for."
    return ""


def dry_run_text(config: PromptConfig, path: str, max_calls: int | None = None) -> str:
    tests = sum(p.role == "test" for p in config.prompts)
    lines = [
        f"Test plan: {path}",
        f"Case: {config.case_id or 'not named'}",
        f"Config hash: {config.config_hash}",
        "",
        f"Prompts: {len(config.prompts)} ({tests} test, {len(config.prompts) - tests} control)",
        *(f"  {n}. [{p.role}, {p.kind}] {p.id}: {p.text}" for n, p in enumerate(config.prompts, 1)),
        "",
        f"Providers: {len(config.providers)} (web search on)",
        *(f"  {name}: {PLAN_MODELS[name]}" for name in config.providers),
        "",
        f"runs_per_prompt: {config.runs_per_prompt}",
        planned_text(config),
        f"max_calls: {config.max_calls}",
    ]
    if over_limit(config, max_calls):
        lines.append(f"Warning: {over_limit(config, max_calls)} A live run would stop.")
    return "\n".join([*lines, "", "Dry run: no API calls made."])
