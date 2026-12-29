# Case 4: Mergers, acquisitions and rebrands

<!-- Generated from catalog/cases.yaml. Change that file, not this page. -->

Tested: not tested

## The case

A company was bought, merged or renamed. Tools keep describing the old company, or do not connect the old name to the new one.

## The pattern

The current Organization keeps the old name in alternateName and the registered name in legalName. A company that was absorbed and no longer exists carries dissolutionDate. One that still trades under the buyer uses parentOrganization.

## schema.org terms it uses

- `Organization`: `name`, `legalName`, `alternateName`, `dissolutionDate`, `parentOrganization`

## What the visible sentence says

What happened, to whom, and when, in one sentence on the page about the company.

## Sentence template

`<old name> became part of <new name> in <year> and now trades as <current name>.`

## What cannot be said

No property says 'acquired by', 'merged into' or 'formerly called'.

## Sources

- <https://schema.org/dissolutionDate>
- <https://schema.org/legalName>

## Test evidence

No controlled before and after test yet.
