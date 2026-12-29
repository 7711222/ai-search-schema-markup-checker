# Test protocol

This page explains the test in plain words. The rules themselves are in `PREREGISTRATION.md`, written before any live results. If this page and that file ever disagree, `PREREGISTRATION.md` wins. Do not edit either one after a run has started. If the plan must change, start a new run folder.

## What the test asks

The test asks whether one change to a site changed what the AI tools answer. It uses the OpenAI, Anthropic (Claude) and Perplexity APIs, with web search on, a fresh request each time, and a pinned model where the provider offers one. Gemini is not used.

The default is 5 runs per prompt per engine. A plan with 5 test prompts and 2 control prompts makes 105 calls per phase, and 315 calls across the three phases.

## The three phases

1. Baseline 1, with no site change.
2. Baseline 2, at least 7 days later, still with no site change. This measures how much answers drift on their own.
3. Make one change. Wait up to 21 days for evidence that the engines could see it: the new text is in the raw HTML, and a server log or a public index shows it.
4. The After run, then `proof compare`.

Control prompts ask about facts the change will not touch. If the controls move as much as the test prompts, the cause is not the change.

## How an answer is scored

Scoring only matches text and links. No AI grades anything. `PREREGISTRATION.md` leaves five points open. John accepted these readings:

1. **Several expected facts.** The answer must contain all of them to count as a `yes`. Each fact is also recorded on its own.
2. **Mentions.** These count only on `kind: unnamed` prompts. The answer counts if it contains any of the prompt's expected facts or the domain of any expected source. So on an unnamed prompt, make the business name the only expected fact.
3. **Exact wording.** The fact must appear in the answer word for word. Capital letters don't matter, curly and straight quotes and apostrophes count as the same, and so do hyphens, en dashes and em dashes. Nothing else is forgiven: "on site" doesn't match "on-site", and a misspelling is a miss. Saved answers keep their original characters.
4. **Citations.** An expected source that is only a domain matches any page on that domain or its subdomains. A full address matches only that page. The link must be one the API lists as a source. A web address that only appears in the answer's text doesn't count.
5. **No search ran.** These answers come from the model's memory. They are left out of the main `x of n` and counted in their own group.

A failed or empty answer is left out of the count and listed separately. If an engine has no valid answers in a phase, the result is `no data`, never `0`.

The primary measure is the expected citation rate on the test prompts. Each engine is judged on its own. Citation rates are not compared between engines: Perplexity counts every page its search returned, and the others count only pages the answer cites.

## The pass rule

Applied separately to each engine. Points are percentage points, worked out from the exact counts.

| Outcome | When |
|---|---|
| `change` | All five hold: After differs from the average of the two baselines by at least 20 points; the two baselines differ by less than 10 points; the control prompts moved by less than 10 points; the seen check passed; the model was the same in all three phases. |
| `no change found` | Rules 2 to 5 hold, and After is within 10 points of the baseline average. |
| `change not seen` | The seen check did not pass within 21 days. This says nothing about whether the change works. |
| `model changed` | The model name differed between phases. This counts as inconclusive. |
| `inconclusive` | Everything else, such as baselines 10 or more points apart, controls that moved 10 or more points, or an After move between 10 and 20 points. |
| `no data` | The engine has no valid answers in a phase. |

`PREREGISTRATION.md` does not say which outcome wins when several apply. The tool uses the first of these that applies: `no data`, `change not seen`, `model changed`, `inconclusive`, then `change` or `no change found`. The rules table for each engine still shows every rule that failed.

Exactly 10 points from the baseline average counts as `no change found`. Exactly 20 counts as `change`. `change` can mean up or down.

## Why a small test often ends inconclusive

With 2 control prompts and 5 runs, there are 10 control answers. One answer changing moves the control rate by 1 of 10, which is 10 points. The rule needs the controls to move by less than 10 points. So one changed control answer is enough to make the result `inconclusive`, even when the test prompts moved a lot.

The same small count makes the other rules easy to trip. With 5 test prompts and 5 runs, there are 25 test answers, so one answer is 4 points. A move of 3 answers is 12 points: more than 10, but less than 20, which is also `inconclusive`. That is an honest result for a small test. It is not a finding that the change failed.

## What a result does not do

One site is one case study. No single-site result changes any layer's `tested` rating in `catalog/layers.yaml`. A rating changes only after the same result on at least 3 sites, with at least one run by someone other than the person who proposed the layer.

These results show what the APIs answer. A person using the apps may see something different.
