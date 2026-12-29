# PREREGISTRATION.md — Standard Test Protocol & Pass Rule

This protocol is written **before** any live results exist. It fixes the prompts, providers, run count, scoring, and pass rule in advance so nobody can move the goalposts after seeing the answers.

**How any user uses this file:**
1. Copy `prompts.yaml` from the matching hard case in `cases/` (or `cases/_template/prompts.yaml`) into your own run folder (e.g., `runs/my-site-round-1/prompts.yaml`).
2. Fill in your own business name, domain, expected facts, and 2+ control prompts (facts your planned change will **not** touch).
3. Commit `prompts.yaml` **before** running `baseline-1`. Do not edit prompts, providers, run count, scoring, or the pass rule after that commit. If you must change them, start a new run folder.

---

## 1. Engines and Call Rules

- **Engines:** OpenAI, Anthropic (Claude), and Perplexity APIs.
- **Web search:** ON for every call.
- **Session:** Fresh request per run, no conversation history.
- **Model pinning:** Pin a dated model version where the provider offers one. If a model changes between phases, `proof compare` marks the result `model changed` (inconclusive).
- **No Gemini with Google Search:** Google's Gemini API Additional Terms prohibit caching or analyzing Grounded Results.
- **Runs per prompt:** Default **5 runs** per prompt per engine (shown with spread as `x of n`).
  - Example with 7 prompts (5 test + 2 control) × 5 runs × 3 engines = **105 calls per phase** (315 calls across Baseline 1, Baseline 2, and After).

---

## 2. Three-Phase Timeline

1. **Baseline 1 (Day 0):** Run `proof test --label baseline-1` with no site change.
2. **Baseline 2 (Day 7+):** At least 7 days later, with **no site change**, run `proof test --label baseline-2`. This measures normal weekly AI drift.
3. **One Change:** Deploy **one** on-site change (e.g., one hard-case JSON-LD + matching visible sentence in plain server HTML). Record the exact diff and timestamp.
4. **Seen Check (wait up to 21 days):** Confirm the engines could actually see the change:
   - The new visible text and JSON-LD appear in the raw server HTML (`proof check`), **and**
   - Server logs show an AI crawler (e.g., `OAI-SearchBot`, `ClaudeBot`, `PerplexityBot`) fetched the page after the change, or a public search index shows the new text.
5. **After Run:** Once the seen check passes, run `proof test --label after`, then `proof compare --dir <run-folder>`.

---

## 3. Scoring (Deterministic in MVP — No LLM Judge)

For each saved answer, `proof` records:
1. **Expected citation (primary measure):** `yes` if the answer cites an expected URL/domain from `prompts.yaml`.
2. **Expected fact appears:** `yes` if the answer text contains the expected fact string (case-insensitive).
3. **Mention:** `yes` if the answer names the business or domain. Counted **only** on `kind: unnamed` prompts.
4. **Search ran:** `yes` or `no`, as reported by the API. Answers where no search ran come from model memory and are reported separately.
5. **Human accuracy review (optional, does not decide pass/fail):** A person marks each answer `correct`, `wrong`, `missing`, or `unsure` and notes where a wrong fact came from.

- **Missing / failed calls:** Excluded from the `x of n` denominator and listed separately. If an engine has no valid answers in a phase, print `no data`—never `0`.

---

## 4. Pass Rule (Applied Separately to Each Engine)

**Primary measure:** Expected citation rate across all `role: test` prompts for that engine.  
**Threshold:** **20 percentage points.**

| Outcome | Exact Condition |
|---|---|
| **`change`** | ALL FIVE hold: (1) After rate differs from the average of Baseline 1 & Baseline 2 by **≥ 20 percentage points**; (2) Baseline 1 and Baseline 2 differ by **< 10 points**; (3) Control prompts moved by **< 10 points** (after vs baseline average); (4) Seen check passed; (5) Pinned model name was identical across all 3 phases. |
| **`no change found`** | Rules 2–5 hold AND after rate is within **10 percentage points** of the baseline average. |
| **`change not seen`** | Seen check did not pass within 21 days. (Says nothing about whether the pattern works.) |
| **`model changed`** | Provider model name differed between phases. (Treated as inconclusive.) |
| **`inconclusive`** | Everything else (e.g., noisy baselines ≥ 10 pts apart, controls moved ≥ 10 pts, or after delta between 10 and 19.9 pts). |

**Honesty rule:** One site is one case study. No single-site result changes any layer's `tested` rating in `catalog/layers.yaml`.

---

## 5. Included Demo Protocol (Fictional Hard-Case Demo)

Before testing a live business site, users can validate the full pipeline offline using `cases/01-multi-location-service-area/prompts.yaml` (7 prompts: 5 test + 2 control, 5 runs × 3 engines = 105 planned calls) with `--dry-run` and the saved fixture runs in `tests/fixtures/compare-*`.
