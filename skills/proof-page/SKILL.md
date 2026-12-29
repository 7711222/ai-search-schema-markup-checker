---
name: proof-page
description: Writes the schema.org markup and the matching visible sentences for one page, from the fact file and the site-wide schema plan. Use it after the plan exists and one page at a time.
---

# One page: markup and visible sentences

You write three files for one page: the markup, the same facts as visible sentences, and a parity report. A person reviews them. You never change a website.

## What you need

1. The fact file (`facts.yaml`).
2. The site-wide plan (`schema-plan.yaml`). If there is none, run the `proof-plan` skill first.
3. The page's URL path.

## Steps

1. Run `proof build --facts <facts.yaml> --plan <schema-plan.yaml> --page <path> --out <folder>`. It writes `snippet.jsonld`, `visible.md` and `parity.md` with plain code. It makes no API calls.
2. If the plan lists a hard case for this page, open `cases/<number>-<id>/case.md` and check that the markup follows its pattern and that the visible sentence says what the case asks.
3. Rewrite the visible sentences so they read naturally in the page's own copy. Keep every name spelled exactly as in the markup. Keep every fact.
4. Run `proof check-draft --dir <folder> --facts <facts.yaml>`. Fix what it reports and run it again until it prints "Draft OK".
5. Show the owner the three files and stop.

## Where identifiers go

- Machine identifiers stay in the markup: `@id` values, Wikidata numbers and other IDs a visitor would never read. They do not go in titles, image text or captions.
- Every fact in the markup also appears in a visible sentence on the same page.
- An identifier a person would check, such as a license or registration number, is written out in the copy with a link to the official record.
- The markup goes in the HTML the server sends. It is not added by JavaScript.
- No hidden text, and no lines that tell an AI tool how to describe the site.

## Rules

- You may not add a fact. Every fact comes from the fact file and carries its source.
- A field listed under `unsure` in the fact file is left out of the markup and listed in the parity report.
- Use only types and properties that exist in `catalog/schemaorg-terms.json`.
- Do not invent a price, a rating, a review or a credential to make a rich result appear.
