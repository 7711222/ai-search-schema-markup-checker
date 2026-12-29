---
name: proof-plan
description: Writes a site-wide schema plan from a site's URL list and fact file. Use it before any page markup is written, or when a site has a hard case such as several locations, a merger, or a person and a company on one site.
---

# Site-wide schema plan

You write one plan that the site owner keeps. It says which thing the site describes on which URL, what each thing is called, and which schema.org types go on which kind of page. You do not write page markup here. You never change a website.

## What you need

1. The URL list as a CSV file with the columns `url, parent_url, page_type, keyword`. The owner can export it from Google Sheets or Excel.
2. The fact file (`facts.yaml`). If there is none, ask the owner for the facts. Do not collect them from memory.

## Steps

1. Run `proof plan --urls <urls.csv> --facts <facts.yaml> --out <folder>`. It writes a first `schema-plan.yaml` and `schema-plan.md` with plain code. It makes no API calls.
2. Read the "hard cases found" list in the plan. For each one, open `cases/<number>-<id>/case.md` and apply its pattern. Write the decision in one sentence under `hard_cases`.
3. Check the entity map. Every thing has one `@id` and one home URL. No two things share a home URL unless a hard case says so.
4. Check the names. Each name has one exact spelling. If the site spells a name two ways, list both under `open_questions` and ask the owner which is right.
5. Check each page row. It names its page type, its main entity, and the visible sentences that page must carry.
6. Put every fact you could not confirm under `open_questions`. Ask the owner. Do not fill a gap with a guess.
7. Show the owner `schema-plan.md` and stop.

## Rules

- Use only facts from the fact file or from pages on the owner's own site. Give the source of each.
- Use only schema.org types and properties that exist in `catalog/schemaorg-terms.json`.
- Follow the page-type defaults in `catalog/page-types.yaml`. If the plan departs from one, write the reason.
- Do not add ratings, reviews, awards or credentials the fact file does not hold.
- Do not tell the owner to create a Wikidata item.
- Say "not measured" where nothing was measured. This plan does not predict rankings or citations.
