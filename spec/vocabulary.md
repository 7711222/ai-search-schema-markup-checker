# Vocabulary

The shared vocabulary is the agreed wording of each hard case's visible sentence, with the nearest schema.org properties beside it. A term enters this page when a case uses it. The wording is copied from `catalog/cases.yaml`. Change that file, not this page, and then write this page again.

These are plain words for the visible page. They are not new schema.org types. A case's pattern may use only types and properties that exist in schema.org.

| Case | What the visible sentence says | Sentence template | Nearest schema.org properties |
|---|---|---|---|
| 1. Similar or colliding names, and coined names corrected as typos | Which business this is, where it is, what it does, and which similar names it is not. | `<business name> is a <what it is> in <place>. It is not connected to <similar name>.` | `Organization`: `name`, `legalName`, `alternateName`, `disambiguatingDescription`, `sameAs`, `url` |
| 2. A person and their company | Who the person is, what the company is, and how the two are related. | `<person name> is the founder of <company name>, a <what it is> in <place>.` | `Person`: `name`, `worksFor`, `sameAs`, `url`. `Organization`: `name`, `founder`, `url`. `ProfilePage`: `mainEntity` |
| 3. Several locations of one organization | On each location page: that it is a location of the named business, with that location's own address and phone. | `<location name> is a location of <business name>.` | `Organization`: `name`, `url`, `department`. `LocalBusiness`: `name`, `parentOrganization`, `address`, `telephone`, `url`. `PostalAddress`: `streetAddress`, `addressLocality`, `addressRegion`, `postalCode` |
| 4. Mergers, acquisitions and rebrands | What happened, to whom, and when, in one sentence on the page about the company. | `<old name> became part of <new name> in <year> and now trades as <current name>.` | `Organization`: `name`, `legalName`, `alternateName`, `dissolutionDate`, `parentOrganization` |
| 5. An umbrella service made of sub-services | The umbrella service by name, and the list of what it includes, on one page. | `<umbrella service> includes <sub-service>, <sub-service> and <sub-service>.` | `Service`: `name`, `provider`, `hasOfferCatalog`. `OfferCatalog`: `name`, `itemListElement`. `Offer`: `itemOffered` |
| 6. A business that fits more than one type, or none | What the business does, in its buyers' words, with each line of work named. | `<business name> does <first line of work> and <second line of work>.` | `Organization`: `name`, `description`, `additionalType`, `knowsAbout` |
| 7. B2B products sold through distributors with no public price | Who makes the product, that it is sold through distributors, and how to ask for a price. | `<product name> is made by <maker> and sold through authorized distributors. Prices are given on request.` | `Product`: `name`, `manufacturer`, `mpn`, `sku`, `additionalProperty` |
| 8. Questions and answers inside an editorial page | Each question and its answer in the body, word for word as in the markup. | `<the question as asked>? <the answer in one or two sentences>.` | `Article`: `headline`, `hasPart`. `Question`: `name`, `acceptedAnswer`. `Answer`: `text` |
| 9. Markup added by JavaScript | The same facts, in text that is also in the server's HTML. | None for this case. | None for this case. |

The markup and the visible sentence use the exact same spelling of every name. The markup goes in the HTML the server sends.
