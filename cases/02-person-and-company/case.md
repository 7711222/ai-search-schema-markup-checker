# Case 2: A person and their company

<!-- Generated from catalog/cases.yaml. Change that file, not this page. -->

Tested: not tested

## The case

A site is about a person and also about the company that person runs. Tools describe one and lose the other, or merge them.

## The pattern

One Person and one Organization, each with its own @id, joined by founder and worksFor. Each page names one of the two as its subject with mainEntity. The person's page can be a ProfilePage.

## schema.org terms it uses

- `Person`: `name`, `worksFor`, `sameAs`, `url`
- `Organization`: `name`, `founder`, `url`
- `ProfilePage`: `mainEntity`

## What the visible sentence says

Who the person is, what the company is, and how the two are related.

## Sentence template

`<person name> is the founder of <company name>, a <what it is> in <place>.`

## What cannot be said

Nothing says which of the two a shared name means.

## Sources

- <https://schema.org/founder>
- <https://schema.org/worksFor>
- <https://schema.org/ProfilePage>

## Test evidence

No controlled before and after test yet.
