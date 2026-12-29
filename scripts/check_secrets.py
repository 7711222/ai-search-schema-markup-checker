#!/usr/bin/env python3
"""Pre-commit check: block any commit that contains an API key or a local settings file.

Scanners comb public repositories for leaked keys around the clock, so a key that reaches
GitHub must be treated as stolen. This stops it before the commit is made.

Usage: python scripts/check_secrets.py FILE [FILE ...]   (pre-commit passes the staged files)
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

PATTERNS = {
    "Anthropic key": re.compile(r"sk-ant-[A-Za-z0-9_\-]{20,}"),
    "OpenAI key": re.compile(r"sk-(?:proj-|svcacct-|admin-)?[A-Za-z0-9_\-]{32,}"),
    "Perplexity key": re.compile(r"pplx-[A-Za-z0-9]{32,}"),
    "Google API key": re.compile(r"AIza[0-9A-Za-z_\-]{35}"),
    "GitHub token": re.compile(r"gh[pousr]_[A-Za-z0-9]{36,}"),
    "private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
}
BLOCKED_NAMES = re.compile(r"(^|/)(\.env(\..*)?|.*\.local\.(ya?ml|json|toml)|settings\.local\.yaml)$")


def problems(path: Path) -> list[str]:
    found = []
    if BLOCKED_NAMES.search(path.as_posix()) and path.name != ".env.example":
        found.append(f"{path}: local settings files hold keys and must never be committed.")
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except (OSError, UnicodeDecodeError):
        return found
    for name, pattern in PATTERNS.items():
        for match in pattern.finditer(text):
            line = text.count("\n", 0, match.start()) + 1
            found.append(f"{path}:{line}: looks like a {name}.")
    return found


def main(argv: list[str]) -> int:
    issues = [p for arg in argv for p in problems(Path(arg)) if Path(arg).is_file() or BLOCKED_NAMES.search(arg)]
    for issue in issues:
        print(issue, file=sys.stderr)
    if issues:
        print("Commit blocked. Remove the key (and revoke it if it was ever pushed).", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
