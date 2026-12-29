"""robots.txt matching as defined in RFC 9309 (https://www.rfc-editor.org/rfc/rfc9309).

- A crawler obeys the groups whose user-agent matches its product token (case-insensitive);
  if none match, the "*" groups; if there are none, everything is allowed.
- The most specific (longest) matching rule wins; on a tie, allow wins.
- "*" matches any characters and "$" anchors the end of the path.
- An empty Disallow matches nothing.
"""

from __future__ import annotations

from dataclasses import dataclass, field


MAX_CHARS = 512_000  # RFC 9309 asks crawlers to read at least this much


@dataclass
class Rule:
    allow: bool
    pattern: str

    def matches(self, path: str) -> bool:
        if not self.pattern:
            return False
        anchored = self.pattern.endswith("$")
        first, *rest = (self.pattern[:-1] if anchored else self.pattern).split("*")
        if not path.startswith(first):
            return False
        if not rest:
            return not anchored or path == first
        # Each piece is looked for once, left to right. A regular expression can take hours on a hostile pattern.
        at, last = len(first), rest.pop() if anchored else ""
        for piece in rest:
            at = path.find(piece, at)
            if at < 0:
                return False
            at += len(piece)
        return path.endswith(last) and len(path) - len(last) >= at


@dataclass
class Group:
    agents: list[str] = field(default_factory=list)
    rules: list[Rule] = field(default_factory=list)


@dataclass
class Robots:
    groups: list[Group]
    sitemaps: list[str]

    def rules_for(self, token: str) -> list[Rule]:
        token = token.lower()
        named = [g for g in self.groups if token in g.agents]
        chosen = named or [g for g in self.groups if "*" in g.agents]
        return [rule for group in chosen for rule in group.rules]

    def allowed(self, token: str, path: str) -> bool:
        if path == "/robots.txt":
            return True
        best: Rule | None = None
        for rule in self.rules_for(token):
            if not rule.matches(path):
                continue
            if best is None or len(rule.pattern) > len(best.pattern):
                best = rule
            elif len(rule.pattern) == len(best.pattern) and rule.allow:
                best = rule
        return True if best is None else best.allow


def parse(text: str) -> Robots:
    groups: list[Group] = []
    sitemaps: list[str] = []
    current: Group | None = None
    last_was_agent = False
    for raw in text[:MAX_CHARS].splitlines():
        line = raw.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        key, value = (part.strip() for part in line.split(":", 1))
        key = key.lower()
        if key == "user-agent":
            if current is None or not last_was_agent:
                current = Group()
                groups.append(current)
            current.agents.append(value.lower())
            last_was_agent = True
            continue
        last_was_agent = False
        if key in ("allow", "disallow") and current is not None:
            current.rules.append(Rule(allow=key == "allow", pattern=value))
        elif key == "sitemap" and value:
            sitemaps.append(value)
    return Robots(groups=groups, sitemaps=sitemaps)
