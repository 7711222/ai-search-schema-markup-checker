> **EXAMPLE ONLY. FAKE DATA.** This is the layout `proof compare` writes. Every number, date and answer is invented. No API was called.

# Before and after comparison

- **Case:** `01-multi-location-service-area`
- **Expected sources:** `example-regional-trades.com`
- **Change tested:** EXAMPLE ONLY, FAKE DATA. Add branch LocalBusiness JSON-LD (parentOrganization + areaServed) and matching visible on-site service sentence to /locations/palm-desert/.
- **Protocol:** `PREREGISTRATION.md`, 5 runs per prompt, web search on for every call

> These results show what the APIs answer. A person using the apps may see something different.

## Results

One result per engine, in the order of the test plan. This is not a ranking.

| Engine | Result |
|---|---|
| OpenAI | **change** |
| Anthropic (Claude) | **no change found** |
| Perplexity | **inconclusive** |

## OpenAI: change

- After is 30 points higher than the baseline average, and the other four rules hold.

| Measure | Baseline 1 | Baseline 2 | After | After vs. baseline average |
|---|---|---|---|---|
| **Expected citation, test prompts (decides the result)** | 4 of 25 (16%) | 5 of 25 (20%) | 12 of 25 (48%) | +30 points |
| Expected citation, control prompts (rule 3) | 8 of 10 (80%) | 8 of 10 (80%) | 8 of 10 (80%) | 0 points |
| Expected fact, test prompts (shown only) | 5 of 25 (20%) | 6 of 25 (24%) | 14 of 25 (56%) | +34 points |
| Mention, unnamed prompts (shown only) | 1 of 5 (20%) | 1 of 5 (20%) | 2 of 5 (40%) | +20 points |

| Rule | Found | Met? |
|---|---|---|
| 1. After is at least 20 points from the baseline average | +30 points | yes |
| 2. The two baselines are less than 10 points apart | 4 points | yes |
| 3. The control prompts moved less than 10 points | 0 points | yes |
| 4. There is evidence that the engines saw the change | recorded | yes |
| 5. The model was the same in all three phases | same | yes |

- **How this engine's citations are counted:** pages the answer cites.
- **Model asked for:** `openai-example-2027-01-01` in all three phases
- **Model the API reported:** `openai-example-2027-01-01` in all three phases
- **Failed or empty calls, left out:** none
- **Answers where no search ran, left out:** none

## Anthropic (Claude): no change found

- After is within 10 points of the baseline average (+6 points), and rules 2 to 5 hold.

| Measure | Baseline 1 | Baseline 2 | After | After vs. baseline average |
|---|---|---|---|---|
| **Expected citation, test prompts (decides the result)** | 6 of 25 (24%) | 5 of 25 (20%) | 7 of 25 (28%) | +6 points |
| Expected citation, control prompts (rule 3) | 8 of 10 (80%) | 8 of 10 (80%) | 8 of 10 (80%) | 0 points |
| Expected fact, test prompts (shown only) | 7 of 25 (28%) | 6 of 25 (24%) | 8 of 25 (32%) | +6 points |
| Mention, unnamed prompts (shown only) | 1 of 5 (20%) | 1 of 5 (20%) | 1 of 5 (20%) | 0 points |

| Rule | Found | Met? |
|---|---|---|
| 1. After is at least 20 points from the baseline average | +6 points | no |
| 2. The two baselines are less than 10 points apart | 4 points | yes |
| 3. The control prompts moved less than 10 points | 0 points | yes |
| 4. There is evidence that the engines saw the change | recorded | yes |
| 5. The model was the same in all three phases | same | yes |

- **How this engine's citations are counted:** pages the answer cites.
- **Model asked for:** `anthropic-example-2027-01-01` in all three phases
- **Model the API reported:** `anthropic-example-2027-01-01` in all three phases
- **Failed or empty calls, left out:** none
- **Answers where no search ran, left out:** none

## Perplexity: inconclusive

- The two baselines are 20 points apart. The rule needs less than 10.

| Measure | Baseline 1 | Baseline 2 | After | After vs. baseline average |
|---|---|---|---|---|
| **Expected citation, test prompts (decides the result)** | 8 of 25 (32%) | 13 of 25 (52%) | 15 of 22 (68.2%) | +26.2 points |
| Expected citation, control prompts (rule 3) | 8 of 10 (80%) | 8 of 10 (80%) | 8 of 10 (80%) | 0 points |
| Expected fact, test prompts (shown only) | 10 of 25 (40%) | 12 of 25 (48%) | 16 of 22 (72.7%) | +28.7 points |
| Mention, unnamed prompts (shown only) | 2 of 5 (40%) | 2 of 5 (40%) | 3 of 4 (75%) | +35 points |

| Rule | Found | Met? |
|---|---|---|
| 1. After is at least 20 points from the baseline average | +26.2 points | yes |
| 2. The two baselines are less than 10 points apart | 20 points | no |
| 3. The control prompts moved less than 10 points | 0 points | yes |
| 4. There is evidence that the engines saw the change | recorded | yes |
| 5. The model was the same in all three phases | same | yes |

- **How this engine's citations are counted:** every page the search returned.
- **Model asked for:** `perplexity-example-2027-01-01` in all three phases
- **Model the API reported:** `perplexity-example-2027-01-01` in all three phases
- **Failed or empty calls, left out:** 0 in Baseline 1, 0 in Baseline 2, 1 in After
  - After, 1 call: RuntimeError: HTTP 503: made-up failure
- **Answers where no search ran, left out:** 0 in Baseline 1, 0 in Baseline 2, 2 in After

These answers came from the model's memory. They don't affect the result:

| Measure | Baseline 1 | Baseline 2 | After | After vs. baseline average |
|---|---|---|---|---|
| Expected citation, test prompts | no data | no data | 0 of 2 (0%) | no data |
| Expected fact, test prompts (shown only) | no data | no data | 0 of 2 (0%) | no data |

## Run details

- **Baseline 1:** 2027-01-04 17:00:00 UTC to 2027-01-04 18:00:00 UTC, 105 calls
- **Baseline 2:** 2027-01-11 17:00:00 UTC to 2027-01-11 18:00:00 UTC, 105 calls
- **After:** 2027-01-20 17:00:00 UTC to 2027-01-20 18:00:00 UTC, 105 calls
- **Change made:** 2027-01-12T09:00:00-08:00
- **Evidence that the engines saw it:** EXAMPLE ONLY, FAKE DATA. Server log: OAI-SearchBot, ClaudeBot and PerplexityBot fetched /locations/palm-desert/ on 2027-01-14.
- **Test plan fingerprint:** `534323f3004ac95560acfef4ba2c3fa8aa803871d00775ca125a263452d979d2`, the same in all three runs

## How to read this

- **x of n:** n is the number of answers where the API reported a search. Failed calls and answers without a search are left out of it and listed for each engine.
- **Points** are percentage points. Each result is worked out from the exact counts, not the rounded percentages.
- **Baseline average** is the average of the two baseline rates.
- **When several results apply,** the first of these is used: `no data`, `change not seen`, `model changed`, `inconclusive`, then `change` or `no change found`. The rules table for each engine still shows every rule that failed.
- **Exactly 10 points** from the baseline average counts as `no change found`. Exactly 20 counts as `change`.
- **`change` can mean up or down.** It says the rate moved by more than the rule allows for drift. It doesn't prove why.
- **The evidence is the owner's own note.** The tool records it but can't check it.

## Limitations

- **One site is one case study.** No single-site result changes any layer's `tested` rating in `catalog/layers.yaml`.
- **Engines can't be compared with each other.** They count citations differently, as each section says.
- These counts don't predict rankings, traffic or revenue.
- Scoring matches text and links only. It doesn't check whether an answer is accurate; that takes a person.

**These results show what the APIs answer. A person using the apps may see something different.**

Generated by AI Search Schema Markup Checker 0.3.0 (John Strozier). Produced with the help of AI tools.
