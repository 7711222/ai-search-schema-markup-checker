# Sample page build

What `build` writes for one page. This sample is the page `/locations/northtown/` from `examples/facts.example.yaml`, a made-up business. It follows hard case 3, several locations of one organization.

## 1. The markup (`snippet.jsonld`)

It goes in the HTML the server sends. It is not added by JavaScript.

```json
{
  "@context": "https://schema.org",
  "@graph": [
    {
      "@type": "LocalBusiness",
      "@id": "https://example.com/locations/northtown/#location",
      "name": "Example Pump Service Northtown",
      "url": "https://example.com/locations/northtown/",
      "telephone": "+1-555-0100",
      "address": {
        "@type": "PostalAddress",
        "streetAddress": "100 Example Street",
        "addressLocality": "Northtown",
        "addressRegion": "EX",
        "postalCode": "00000"
      },
      "parentOrganization": {
        "@type": "Organization",
        "@id": "https://example.com/#organization",
        "name": "Example Pump Service",
        "url": "https://example.com/"
      }
    }
  ]
}
```

## 2. The visible sentences (`visible.md`)

The same facts, in words a visitor reads, with the exact same names.

> Example Pump Service Northtown is a location of Example Pump Service. The address is 100 Example Street, Northtown, EX 00000. The phone number is +1-555-0100.

## 3. The parity report (`parity.md`)

| Fact | In the markup | In the visible text |
|---|---|---|
| Location name: Example Pump Service Northtown | yes | yes |
| Parent organization: Example Pump Service | yes | yes |
| Street: 100 Example Street | yes | yes |
| Town: Northtown | yes | yes |
| Region: EX | yes | yes |
| Postal code: 00000 | yes | yes |
| Phone: +1-555-0100 | yes | yes |

Parity OK: 7 facts in the markup, 7 in the visible text. Left out as unsure: 0.

Every type and property in the markup exists in `catalog/schemaorg-terms.json`. A person reviews these three files before anything goes on a site. The tool never changes a website.
