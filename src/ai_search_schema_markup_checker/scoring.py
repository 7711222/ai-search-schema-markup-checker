"""Score each answer, fact by fact: correct, wrong, missing or unsure.

An automated judge does the scoring. Anything it can't decide with confidence is "unsure"
and goes to a person; the tool never guesses. Without a judge, every fact is "unsure".
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from .engines import Answer
from .questions import Fact, Question

LABELS = ("correct", "wrong", "missing", "unsure")

JUDGE_SYSTEM = """You check what an AI assistant said about one company against that company's own facts.

For each fact, read the answer and choose one label:
- correct: the answer states this fact, and states it accurately.
- wrong: the answer states something about this that contradicts the fact. This includes describing a \
different company with a similar name as if it were this one.
- missing: the answer doesn't address this fact.
- unsure: you can't tell, for example the answer is vague, hedged, or the fact can't be checked from the text.

Judge only from the answer text. Don't use your own knowledge of the company. When a fact is wrong, copy \
the exact words from the answer that are wrong into wrong_claim. Otherwise leave wrong_claim empty."""

SCHEMA = {
    "type": "object",
    "properties": {
        "facts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "label": {"type": "string", "enum": list(LABELS)},
                    "wrong_claim": {"type": "string"},
                    "reason": {"type": "string"},
                },
                "required": ["id", "label", "wrong_claim", "reason"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["facts"],
    "additionalProperties": False,
}


@dataclass
class Score:
    answer_index: int
    engine: str
    setting: str
    question_id: str
    repeat: int
    fact_id: str
    label: str
    wrong_claim: str = ""
    reason: str = ""
    judged_by: str = ""  # judge model, "person", or "none"


def judge_prompt(company: str, question: Question, answer: Answer, facts: list[Fact]) -> str:
    lines = [f"Company: {company}", "", f"Question asked: {question.text}", "", "Answer:", answer.text, "",
             "Facts to check (id: fact):"]
    lines += [f"- {f.id}: {f.statement}" for f in facts]
    return "\n".join(lines)


def score_answer(index: int, company: str, question: Question, answer: Answer, facts: list[Fact],
                 client=None, model: str = "") -> list[Score]:
    """Return one Score per fact the question tests."""
    def make(fact_id: str, label: str, wrong: str = "", reason: str = "", by: str = "") -> Score:
        return Score(index, answer.engine, answer.setting, answer.question_id, answer.repeat,
                     fact_id, label, wrong, reason, by)

    if answer.error:
        return []  # no answer to score; the report counts errors separately
    if not answer.text:
        return [make(f.id, "missing", reason="The answer was empty.", by="rule") for f in facts]
    if client is None:
        return [make(f.id, "unsure", reason="No judge was available.", by="none") for f in facts]
    try:
        verdicts = _ask_judge(client, model, judge_prompt(company, question, answer, facts))
    except Exception as exc:  # a failed judge call means a person decides
        return [make(f.id, "unsure", reason=f"The judge call failed: {type(exc).__name__}", by="none") for f in facts]
    by_id = {v.get("id"): v for v in verdicts}
    out = []
    for fact in facts:
        verdict = by_id.get(fact.id)
        if not verdict or verdict.get("label") not in LABELS:
            out.append(make(fact.id, "unsure", reason="The judge gave no usable verdict.", by=model))
            continue
        label = verdict["label"]
        if question.custom and label == "missing":
            continue  # a user's own question isn't expected to cover every fact
        out.append(make(fact.id, label, verdict.get("wrong_claim", "") if label == "wrong" else "",
                        verdict.get("reason", ""), model))
    return out


def _ask_judge(client, model: str, prompt: str) -> list[dict]:
    response = client.beta.messages.create(
        model=model,
        max_tokens=16000,
        system=JUDGE_SYSTEM,
        messages=[{"role": "user", "content": prompt}],
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",  # if the judge model declines, the API retries on a fallback model
    )
    if response.stop_reason == "refusal":
        raise RuntimeError("judge declined")
    text = next(b.text for b in response.content if b.type == "text")
    return json.loads(text)["facts"]
