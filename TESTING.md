# How to test this

Thank you for trying it. This is an early version. It has passed its own tests on made-up businesses. You are among the first to try it on real sites. Steps 1 to 4 cost nothing and need no API key.

## Before you start

- Install it with the steps in [README.md](README.md#install).
- Read [SECURITY.md](SECURITY.md). It takes two minutes.
- Use only a site you own, or one whose owner said yes.
- Don't put anything it writes on a live site until a person has read every line.

## 1. Check a page you know well

```bash
proof check https://your-site.example
```

It opens that page, plus the site's robots.txt, sitemap and llms.txt, and the profile links in its labels. It changes nothing.

**Tell us:** which error is wrong? Which real problem did it miss? Which line did you not understand?

## 2. Plan and build the example

```bash
proof bible --urls examples/urls.example.csv --facts examples/facts.example.yaml --out out/plan
proof build --facts examples/facts.example.yaml --page /locations/northtown/ --out out/northtown
proof check-draft --dir out/northtown --facts examples/facts.example.yaml
```

The last line should print `Draft OK`. Look in `out/northtown`: `snippet.html` is the markup, `visible.md` is the same facts in sentences, and `parity.md` compares the two.

`Draft OK` means the markup matches the fact file. It does not mean the facts are true.

## 3. Build a page for a real business

Copy `examples/facts.example.yaml` to `my-facts.yaml` and put in the real facts. Set `site` to the real address. List any field you're not sure of under `unsure`. Then use the `home_url` of one of your entries as the page:

```bash
proof build --facts my-facts.yaml --page /your/page/ --out out/my-page
proof check-draft --dir out/my-page --facts my-facts.yaml
```

Each build needs a new `--out` folder. Earlier builds are never overwritten.

**Tell us:** was anything it wrote untrue? Which fact did you have no place for?

## 4. Try to fool it

Change a phone number, a name or a price in `out/my-page/snippet.jsonld` or `visible.md`, then run `proof check-draft` again. It should refuse.

**Tell us:** did you get a false fact past it? This is the most useful thing you can find.

## 5. See what a paid test would do, for nothing

```bash
proof test --config cases/01-multi-location-service-area/prompts.yaml --dry-run
```

This prints the plan and sends nothing. Leave off `--dry-run` only if you want to spend your own money: the run uses your API keys, and the AI companies bill you. It shows an estimate and asks first. This part has never been run against the live AI services, so please don't rely on its estimate yet.

## Already known, no need to report

- Similar names: only the first name under `not_to_be_confused_with` is written.
- A location's email and country are left out of its page.
- With `--plan`, breadcrumb names are web paths such as `/locations/`, not page titles.
- In the page list, `/about` and `/about/` count as two pages.
- `--case` does nothing yet.
- `proof check` misses a robots.txt block when the file starts with a hidden byte-order mark, misses `noarchive, none` in the page's `X-Robots-Tag` header, and wrongly calls `max-image-preview:none` a block.
- In a paid test, a short fact can match inside a longer word or number: "12" counts as found in "2012".
- `proof test facts.yaml`, the older form without `--config`, shows the number of calls but no cost in dollars.
- It has not been tried on Windows.

## What to send back

Open a [new issue](https://github.com/7711222/ai-search-schema-markup-checker/issues/new/choose) and pick **Report a problem**. Tell us:

1. The command you typed.
2. What it printed, copied as text.
3. What you expected instead.
4. Your system (Mac, Windows or Linux) and what `proof --version` prints.

**Issues are public.** Never post an API key, a `.env` file, or a client's name or private facts. Change the names first if you need to.

Found a security hole? Don't open an issue. Report it privately: see [SECURITY.md](SECURITY.md#found-a-hole).
