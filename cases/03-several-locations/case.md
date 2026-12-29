# Case 3: Several locations of one organization

<!-- Generated from catalog/cases.yaml. Change that file, not this page. -->

Tested: not tested

## The case

One business has more than one location. Tools treat each location as a separate business, or give one location's phone and address for another.

## The pattern

One Organization for the whole business. Each location is a LocalBusiness on its own page, with its own @id, address and phone, linked to the whole with parentOrganization. Departments inside one location use department.

## schema.org terms it uses

- `Organization`: `name`, `url`, `department`
- `LocalBusiness`: `name`, `parentOrganization`, `address`, `telephone`, `url`
- `PostalAddress`: `streetAddress`, `addressLocality`, `addressRegion`, `postalCode`

## What the visible sentence says

On each location page: that it is a location of the named business, with that location's own address and phone.

## Sentence template

`<location name> is a location of <business name>.`

## What cannot be said

No property marks the head office.

## Sources

- <https://schema.org/parentOrganization>
- <https://schema.org/department>
- <https://developers.google.com/search/docs/appearance/structured-data/local-business>

## Test evidence

No controlled before and after test yet.
