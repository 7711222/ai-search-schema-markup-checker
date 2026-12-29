# Case 5: An umbrella service made of sub-services

<!-- Generated from catalog/cases.yaml. Change that file, not this page. -->

Tested: not tested

## The case

A business sells one named service that is made of several smaller services. Tools list the parts and miss the whole, or the other way round.

## The pattern

One Service for the umbrella, with hasOfferCatalog pointing to an OfferCatalog that lists each sub-service.

## schema.org terms it uses

- `Service`: `name`, `provider`, `hasOfferCatalog`
- `OfferCatalog`: `name`, `itemListElement`
- `Offer`: `itemOffered`

## What the visible sentence says

The umbrella service by name, and the list of what it includes, on one page.

## Sentence template

`<umbrella service> includes <sub-service>, <sub-service> and <sub-service>.`

## What cannot be said

No property says a service is made of other services. hasPart applies only to creative works.

## Sources

- <https://schema.org/hasOfferCatalog>
- <https://schema.org/OfferCatalog>

## Test evidence

No controlled before and after test yet.
