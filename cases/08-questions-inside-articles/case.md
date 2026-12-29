# Case 8: Questions and answers inside an editorial page

<!-- Generated from catalog/cases.yaml. Change that file, not this page. -->

Tested: not tested

## The case

An article holds a few questions and answers. Marking the whole page as a FAQ page misdescribes it.

## The pattern

The page stays an Article. Each question in the body is a Question with its accepted answer, attached to the article with hasPart.

## schema.org terms it uses

- `Article`: `headline`, `hasPart`
- `Question`: `name`, `acceptedAnswer`
- `Answer`: `text`

## What the visible sentence says

Each question and its answer in the body, word for word as in the markup.

## Sentence template

`<the question as asked>? <the answer in one or two sentences>.`

## What cannot be said

No agreed way to mark a block of questions inside an article. FAQPage describes a whole page.

## Sources

- <https://schema.org/Question>
- <https://schema.org/FAQPage>

## Test evidence

No controlled before and after test yet.
