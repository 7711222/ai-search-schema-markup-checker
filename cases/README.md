# Hard-Case Library (cases/)

The Hard-Case Library is the center of the AI Search Schema Markup Checker. A hard case is a true fact about a business that schema.org has no clean way to state. Each case pairs today's best schema.org pattern (only real schema.org terms) with the visible sentence that must sit beside it, says what still cannot be said in markup, lists its sources, and carries a Tested status.

**There is one library.** Its single source of truth is the data file catalog/cases.yaml (nine cases). Every case also gets a readable page, cases/<number>-<id>/case.md, generated from that file. Do not add, remove or reword cases, and do not change a case's Tested status. All nine read "not tested" today. None of the patterns has been tested yet.

Check the library with:

    python3 catalog/validate_cases.py
    # Cases OK: 9 cases, 51 property uses checked
    # Page types OK: 9 page types, 17 schema.org types checked

Write the case pages again after a change to the data file:

    python3 -m ai_search_schema_markup_checker.cases

## The nine cases

| # | Case page | Case | Tested | Built sample in this package |
|---|---|---|---|---|
| 1 | [similar-names](01-similar-names/case.md) | Similar or colliding names, and coined names corrected as typos | not tested | cases/02-merger-and-name-collision/ (name-collision half) |
| 2 | [person-and-company](02-person-and-company/case.md) | A person and their company | not tested | none yet (first three to build: yes) |
| 3 | [several-locations](03-several-locations/case.md) | Several locations of one organization | not tested | cases/01-multi-location-service-area/; examples/sample-page-build.md |
| 4 | [mergers-and-rebrands](04-mergers-and-rebrands/case.md) | Mergers, acquisitions and rebrands | not tested | cases/02-merger-and-name-collision/ (merger half) |
| 5 | [umbrella-service](05-umbrella-service/case.md) | An umbrella service made of sub-services | not tested | cases/03-umbrella-and-tiered-services/ |
| 6 | [more-than-one-type](06-more-than-one-type/case.md) | A business that fits more than one type, or none | not tested | none yet |
| 7 | [no-public-price](07-no-public-price/case.md) | B2B products sold through distributors with no public price | not tested | cases/04-tiered-or-non-public-pricing/ (partly: quote-based pricing) |
| 8 | [questions-inside-articles](08-questions-inside-articles/case.md) | Questions and answers inside an editorial page | not tested | none yet |
| 9 | [markup-added-by-javascript](09-markup-added-by-javascript/case.md) | Markup added by JavaScript | not tested | none yet (this is the plain-HTML rule for every case) |

The first three cases to get built samples are similar names, a person and their company, and several locations.

## Worked sample folders kept from the earlier package

These five folders were the first draft of the library. They are kept as worked samples: each has facts.example.yaml, schema.example.jsonld, visible-copy.md and prompts.yaml for a made-up business. They are not separate cases. Each one maps onto the nine-case library like this:

| Sample folder | Maps to library case(s) | Note |
|---|---|---|
| cases/01-multi-location-service-area/ | 3 several-locations | Also covers service at the customer's site, a candidate case (schema.org issue 4895), not one of the nine. |
| cases/02-merger-and-name-collision/ | 1 similar-names and 4 mergers-and-rebrands | The earlier draft joined two cases that v2.1 keeps apart. |
| cases/03-umbrella-and-tiered-services/ | 5 umbrella-service | |
| cases/04-tiered-or-non-public-pricing/ | 7 no-public-price | Tiered or range pricing is close to, but not the same as, "no public price". |
| cases/05-licenses-and-return-terms/ | none of the nine | Licenses and registration numbers are covered by catalog layers 6 and 15 and by the rule that human-checkable IDs go in the copy with a link to the official record. Kept as a sample of that rule. |

cases/_template/ is a blank template for a worked sample. The demo prompts used by PREREGISTRATION.md live in cases/01-multi-location-service-area/prompts.yaml, so these folders stay where they are.

Every schema.org type and property in the five sample JSON-LD files was re-checked against catalog/schemaorg-terms.json on December 29, 2026: all exist.

## Rules for every case

- Only real schema.org types and properties (catalog/schemaorg-terms.json).
- The markup and the visible sentence use the exact same spelling of every name.
- The markup goes in the HTML the server sends, never added by JavaScript.
- Machine identifiers (@id, Wikidata numbers) stay in the markup. A license or registration number a person would check goes in the copy, with a link to the official record.
- No real business in an example without written permission.
- A case's Tested status changes only after the same result on at least 3 sites, with at least one run by someone other than the proposer.
