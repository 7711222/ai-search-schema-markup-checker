"""The facts to score and the questions that test them, both built from the fact file."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .facts import Facts


@dataclass
class Fact:
    id: str
    label: str      # short name for the report, e.g. "Founding year"
    statement: str  # the true fact in one sentence, for the judge


@dataclass
class Question:
    id: str
    text: str
    fact_ids: list[str]
    custom: bool = False  # user-written: facts it doesn't mention aren't counted as missing


def facts_to_score(facts: Facts) -> list[Fact]:
    out = [Fact("what-it-does", "What the company does", facts.description)]
    if facts.founded:
        out.append(Fact("founded", "Founding year", f"{facts.name} was founded in {facts.founded[:4]}."))
    if facts.address and (facts.address.city or facts.address.region):
        place = ", ".join(p for p in (facts.address.city, facts.address.region, facts.address.country) if p)
        out.append(Fact("location", "Where it is based", f"{facts.name} is based in {place}."))
    for offering in facts.offerings:
        out.append(Fact(f"offers-{_slug(offering.name)}", f"Offers {offering.name}",
                        f"{facts.name} offers {offering.name}."))
    for confusion in facts.not_to_be_confused_with:
        out.append(Fact(f"not-{_slug(confusion.name)}", f"Kept apart from {confusion.name}",
                        f"{facts.name} is a different company from {confusion.name}: {confusion.difference}"))
    for i, claim in enumerate(facts.claims, start=1):
        out.append(Fact(f"claim-{i}", f"Claim {i}", claim))
    return out


def questions_for(facts: Facts, scored: list[Fact], custom: list[str] | None = None) -> list[Question]:
    ids = {f.id for f in scored}
    name = facts.name
    out = [Question("what", f"What does {name} do?",
                    ["what-it-does"] + [f for f in ids if f.startswith("not-")])]
    if "location" in ids:
        out.append(Question("where", f"Where is {name} based?", ["location"]))
    if "founded" in ids:
        out.append(Question("founded", f"When was {name} founded?", ["founded"]))
    offers = sorted(f for f in ids if f.startswith("offers-"))
    if offers:
        out.append(Question("offers", f"What products or services does {name} offer?", offers))
    for confusion in facts.not_to_be_confused_with:
        out.append(Question(f"same-as-{_slug(confusion.name)}", f"Is {name} the same company as {confusion.name}?",
                            [f"not-{_slug(confusion.name)}"]))
    claims = sorted(f for f in ids if f.startswith("claim-"))
    if claims:
        out.append(Question("known-for", f"What is {name} known for?", claims))
    for i, text in enumerate(custom or [], start=1):
        out.append(Question(f"custom-{i}", text.strip(), sorted(ids), custom=True))
    for q in out:
        q.fact_ids = sorted(set(q.fact_ids))
    return out


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-") or "item"
