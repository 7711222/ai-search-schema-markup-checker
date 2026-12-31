"""Local settings: which engines to ask, which models, and the API keys.

Keys come from environment variables first, then a `.env` file, then a local settings file
(proof.local.yaml). Git ignores both files. Keys are never written into results, reports or logs.
"""

from __future__ import annotations

import os
import stat
from dataclasses import dataclass, field
from pathlib import Path

import yaml

SETTINGS_FILE = "proof.local.yaml"
ENV_FILE = ".env"

# The engines version 1 offers. Gemini stays in the tables below but is dormant: the command line never uses it.
PROVIDERS = ("openai", "anthropic", "perplexity")

# Default models, checked against each vendor's docs on 2026-12-29 (Gemini: 2026-12-16).
# Edit them in proof.local.yaml.
DEFAULT_MODELS = {
    "openai": "gpt-6.3-astra",       # no dated version published; the model the API reports is stored
    "anthropic": "claude-opus-5-5",  # every Claude model ID is a pinned snapshot
    "perplexity": "perplexity/sonar",  # no dated version published; the model the API reports is stored
    "gemini": "gemini-3.8-flash",    # stable ID
}
JUDGE_MODEL = "claude-opus-5-5"

# Models for `proof test --config`, checked against each vendor's docs on 2026-12-29. PREREGISTRATION.md says to
# pin a dated version where one is offered, so proof.local.yaml can't change these. Edit a line here instead.
PLAN_MODELS = {
    "openai": "gpt-5.5-2026-04-23",    # OpenAI's newer models have no dated version
    "anthropic": "claude-opus-5-6",    # Anthropic documents this name as one fixed version
    "perplexity": "perplexity/sonar",  # no dated version published
}
ENV_KEYS = {
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "perplexity": "PERPLEXITY_API_KEY",
    "gemini": "GEMINI_API_KEY",
}

TEMPLATE = """\
# AI Search Schema Markup Checker local settings. This file can hold API keys: never commit it.
# It is in .gitignore. The best place for keys is a .env file (copy .env.example) or environment
# variables: OPENAI_API_KEY, ANTHROPIC_API_KEY, PERPLEXITY_API_KEY. A key in this file is used only
# when neither of those has one.
# For Anthropic you can also sign in once with `ant auth login` and leave the key empty.

engines:
  openai:
    enabled: true
    api_key: ""
    model: gpt-6.3-astra
  anthropic:
    enabled: true
    api_key: ""
    model: claude-opus-5-5
  perplexity:
    enabled: true
    api_key: ""
    model: perplexity/sonar
  gemini:
    enabled: true
    api_key: ""
    model: gemini-3.8-flash

# The judge scores each answer against the fact file. It runs on Anthropic.
judge:
  model: claude-opus-5-5

# How many times each question is asked per engine and setting.
repeats: 3
"""
_DORMANT = """\
  gemini:
    enabled: true
    api_key: ""
    model: gemini-3.8-flash
"""
V1_TEMPLATE = TEMPLATE.replace(_DORMANT, "")  # what `proof settings` writes


@dataclass
class Engine:
    name: str
    enabled: bool
    model: str
    api_key: str = field(default="", repr=False)  # never shown in reprs or logs


@dataclass
class Settings:
    engines: dict[str, Engine]
    judge_model: str = JUDGE_MODEL
    repeats: int = 3
    warnings: list[str] = field(default_factory=list)

    def active(self) -> list[Engine]:
        return [e for e in self.engines.values() if e.enabled]


def load(path: str | Path | None = None, env: dict | None = None, env_file: str | Path | None = None) -> Settings:
    env = dict(os.environ if env is None else env)
    target = Path(path or SETTINGS_FILE)
    data: dict = {}
    warnings: list[str] = []
    if env_file and Path(env_file).is_file():
        warnings += _too_open(Path(env_file))
        for name, value in read_env_file(env_file).items():
            env[name] = env.get(name) or value
    if target.exists():
        warnings += _too_open(target)
        data = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
    configured = data.get("engines") or {}
    engines = {}
    for name, model in DEFAULT_MODELS.items():
        conf = configured.get(name) or {}
        key = str(env.get(ENV_KEYS[name]) or conf.get("api_key") or "").strip()
        has_credentials = bool(key) or (name == "anthropic" and _anthropic_signed_in(env))
        enabled = bool(conf.get("enabled", True)) and has_credentials
        engines[name] = Engine(name, enabled, str(conf.get("model") or model), key)
    judge = data.get("judge") or {}
    return Settings(engines, str(judge.get("model") or JUDGE_MODEL), int(data.get("repeats") or 3), warnings)


def read_env_file(path: str | Path) -> dict[str, str]:
    """The provider keys in a `.env` file. Every other line is ignored, so the file can't change other settings."""
    wanted = {ENV_KEYS[name] for name in PROVIDERS}
    found: dict[str, str] = {}
    for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
        name, equals, value = line.strip().removeprefix("export ").partition("=")
        name, value = name.strip(), value.strip()
        if not equals or name not in wanted:
            continue
        if value[:1] in ("'", '"'):
            value = value[1:].partition(value[0])[0]
        else:
            value = "" if value.startswith("#") else value.partition(" #")[0].strip()
        if value:
            found[name] = value
    return found


_PERMISSION_BITS = os.name != "nt"  # Windows has none, so a file's mode says nothing about who can read it


def _too_open(path: Path) -> list[str]:
    if _PERMISSION_BITS and path.stat().st_mode & (stat.S_IRGRP | stat.S_IROTH):
        return [f"{path} can be read by other users on this computer. Run: chmod 600 {path}"]
    return []


def _anthropic_signed_in(env) -> bool:
    """`ant auth login` stores a profile the SDK finds on its own; no key needed."""
    if env.get("ANTHROPIC_AUTH_TOKEN") or env.get("ANTHROPIC_PROFILE"):
        return True
    base = Path(env.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "anthropic"
    return base.exists() and any(base.rglob("*"))


def write_template(path: str | Path = SETTINGS_FILE, template: str = TEMPLATE) -> bool:
    target = Path(path)
    if target.exists():
        return False
    target.write_text(template, encoding="utf-8")
    target.chmod(0o600)
    return True
