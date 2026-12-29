# Layer 13: Sitemaps, IndexNow and crawl access

<!-- Generated from catalog/layers.yaml. Change that file, not this page. -->

Cited: does not apply

Tested: not tested

Kind: Access. It lets crawlers reach the pages. Access is a precondition, not proof.

Last reviewed: 2026-12-29

## What it is

Search engines and AI crawlers can discover and read current pages. Facts must be in the HTML the server sends, because major AI crawlers do not run JavaScript (Google's Gemini is the exception, because it uses Googlebot). Check that no CDN or firewall rule blocks AI crawlers that robots.txt allows.

## How a business adds it

Keep the sitemap current, allow AI crawlers in robots.txt, and make sure facts are in the server HTML.

## How to test it

Test sitemap, IndexNow and robots.txt changes separately. Compare server logs and time to discovery. Check this layer first, because it is a precondition for every other layer.

## Cited

Cited: does not apply

Access is a precondition, not proof. An earlier draft said IndexNow feeds Bing and ChatGPT search; no source is linked for the ChatGPT part.

- <https://vercel.com/blog/the-rise-of-the-ai-crawler>

## Tested

Tested: not tested

No controlled before and after test is recorded in the research notes.

No source is linked.

## Official sources

- <https://www.indexnow.org/documentation>
