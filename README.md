# AI Search Schema Markup Checker

[![tests](https://github.com/7711222/ai-search-schema-markup-checker/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/7711222/ai-search-schema-markup-checker/actions/workflows/tests.yml)

**You built a website, for yourself or for a client. You want ChatGPT and other AI tools to find the information on it. They may be getting a blank page, or the wrong facts.**

This checks what they can read. Run one command on your page, and it lists the errors and what to do about each one. You don't need to know SEO.

## Why you need this

You built it with Lovable, Cursor, Claude Code, Next.js or something else. It loads and it looks right. But you see it in a browser, and most AI crawlers don't use one.

- **They may see a blank page.** [Most AI crawlers don't run JavaScript](https://vercel.com/blog/the-rise-of-the-ai-crawler). If your text only shows up after the JavaScript runs, there is nothing for them to read.
- **You may be blocking them.** One line in `robots.txt` or one `noindex` tag can keep your page out.
- **Your code and your page may disagree.** An old phone number or price can sit in the code long after you changed it on the page. Nobody notices, because you can't see it on the screen.
- **They may mix you up with someone else.** If another business has a name like yours, your site has to say which one you are.

You won't find these by looking at the site, and neither will your client. That's why it needs a check.

## Is this your problem?

| What you're seeing | What this checks |
|---|---|
| Your website is not showing up on Google or in ChatGPT | Is the page blocked, marked `noindex`, or missing a sitemap? |
| Your site works in the browser, but AI can't read it | Is the text in the HTML before any JavaScript runs? |
| AI gives an old price, phone number or address | Does your code say the same thing as your page? |
| AI confuses your business with another one | Does your site say who you are, and who you are not? |
| You or your AI tool added schema markup, and you can't tell if it's right | Is it valid, and does it match the page? |

A site can have these symptoms for other reasons too. This finds the errors it can check, and tells you what it couldn't.

## What you get

This is from a real report, on a made-up roofing company:

```text
Fact                     In the labels      On the visible page   Result
-----------------------  -----------------  --------------------  ---------
phone number             +1-503-555-0148    (503) 555-0199        DIFFERENT
price (Roof inspection)  1200.00 USD        $1,500                DIFFERENT
founding date            1998               not found             MISSING
name                     Fernquill Roofing  Fernquill Roofing     same
```

And this is what it says about a page that is built by JavaScript:

```text
error: Only 2 words are in the raw HTML. The text is probably added by JavaScript,
so AI crawlers see an almost empty page.
```

**"Labels" means schema markup, also called JSON-LD or structured data.** It's a block of facts in your page's code that machines read and people don't see: your name, phone number, prices and so on.

## Fix what it finds

The tool finds errors. It doesn't change your site. If you build with an AI coding tool, save the report as a file:

```bash
proof check https://your-site.example --format markdown -o report.md
```

Then give `report.md` to your coding tool and say: "Fix the errors in this report. Don't add any fact I haven't confirmed." Read the changes, publish them, and run the check again.

## What it won't do

It won't get you ranked, and it can't promise that ChatGPT will mention you. It counts errors you can fix. The rule behind it:

> The entity with the least errors wins.

**Who pays.** `proof check`, the hard-case library, `proof bible` and `proof build` are free and use no AI. Drafting a fix uses your own AI tool. `proof test` uses your own API keys, and you pay the AI companies for those calls. The cost depends on how many questions you ask, not on how many pages the site has.

**Size.** It is meant for the owner of a site of up to about 600 pages, not a large publisher. That is guidance, not a limit in the code.

> **This is an early test version.** Start with [TESTING.md](TESTING.md): what to try, what is already known to be wrong, and what to send back. Then read [SECURITY.md](SECURITY.md): what it blocks and what it can't.

## Install

You need Python 3.11 or newer and a terminal. The package isn't on PyPI yet, so download this folder first:

```bash
git clone https://github.com/7711222/ai-search-schema-markup-checker.git
cd ai-search-schema-markup-checker
```

Or click the green **Code** button, choose **Download ZIP**, unpack it, and open a terminal in that folder. Then:

Mac or Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[test]"
```

Windows (PowerShell):

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[test]"
```

The command is `proof`. If a new terminal window can't find it, run the `activate` line again.

## Try it in a minute, with no key

```bash
proof check --html-file tests/fixtures/html/facts-only-in-labels.html
```

That reads one saved page and lists the errors. Now check your own page:

```bash
proof check https://your-site.example
```

It needs no key and no account.

Then read one hard case, such as [similar names](cases/01-similar-names/case.md). The nine cases are in [cases/README.md](cases/README.md).

`proof bible` writes a plan for the pages you list. `proof build --facts <file> --page <path> --out <folder>` writes one page's labels and the same facts in visible sentences. `proof check-draft --dir <folder> --facts <file>` checks that draft. None of these calls an AI or the network.

```bash
proof bible --urls examples/urls.example.csv --facts examples/facts.example.yaml --out out/plan
proof build --facts examples/facts.example.yaml --page /locations/northtown/ --out out/northtown
proof check-draft --dir out/northtown --facts examples/facts.example.yaml
```

AI tools don't run JavaScript, and they read the words on the page, not just the hidden labels. `proof check` reads a page the same way: raw HTML, no scripts. It lists every error it finds, and each error comes with the source that says why it matters.

## Use

```bash
proof check https://example.com
```

Other formats:

```bash
proof check https://example.com --format markdown -o report.md
```

```bash
proof check https://example.com --format json
```

The check needs no key and no AI, and costs nothing. It reads the one page you give it, or [a list of pages you choose](#check-a-list-of-pages-or-one-section).

`--no-lookups` skips the outside lookups (sameAs links, Wikidata and GLEIF). `--verbose` shows notes and every matching fact. The command exits with code 1 if it finds an error, 2 if it couldn't read the page or the site refused it, and 0 otherwise, so you can use it in CI.

### Check a list of pages, or one section

Put the pages in a CSV file, which any spreadsheet can save. The first line holds the column names. Only `url` is needed here; `parent_url`, `page_type` and `keyword` can stay empty. See [examples/urls.example.csv](examples/urls.example.csv).

```bash
proof check --urls pages.csv
```

To check only the listed pages under one path:

```bash
proof check --urls pages.csv --section /locations/
```

If the list has paths such as `/about/` instead of full addresses, add the website's address:

```bash
proof check --urls pages.csv --site https://your-site.example
```

- It opens only the pages in your list, plus robots.txt, the sitemap, llms.txt and the profile links in the labels, once each. It never follows links to other pages or adds pages from the sitemap.
- It checks one website at a time and skips repeated pages with a note.
- It makes one request at a time with a 1-second pause, so 600 pages take at least 10 minutes. Press Ctrl-C to stop and keep what's done.
- If robots.txt doesn't load, it tries once more. If that fails too, the summary says so once, not on every page.
- If the site refuses or doesn't answer three pages in a row, it stops and lists the pages it didn't check.

When the list has two or more pages, the summary has a section called **the same company on every page**. It compares what the labels on each page say about the company that owns the site:

- **Error:** the name, legal name, phone number, email address, street address or founding year differs from page to page.
- **Warning:** the company has more than one `@id`, or an `@id` such as `#organization` that is a different one on every page. Also when only the company ending differs, such as "LLC".
- **By hand:** entries that look like separate branches but all use the home page as their address.

The version on the most pages comes first, so the odd one out is easy to see. The same fact written another way doesn't count as a difference. A page that only points to the company's `@id` has no facts to compare, and the summary says which pages were left out.

After that it shows the pages with the most errors first, then problems that repeat ("40 of 57 pages"), then the pages it couldn't check, which never count as passing. There's no score for the whole site, because one number would hide which pages need work.

Every run gets its own new folder in `check-reports/`, with the summary and a full report for each page. Earlier reports are never overwritten. The exit code is 1 if any page has an error or the pages disagree about the company, 2 if some pages couldn't be checked or the list can't be used, and 0 otherwise.

### Check a saved page, offline

```bash
proof check --html-file page.html
```

Nothing is opened online. A saved file can't show whether the live page loads, what robots.txt says or whether there's a sitemap, so those checks are listed as skipped and no level is given. Save the page's source (View Source in your browser), not the page itself: a browser's Save command can include text that JavaScript added.

### What the results mean

| Mark | Meaning |
|---|---|
| PASS | No errors found. |
| WARN | Worth fixing, but it doesn't hold back a level. |
| FAIL | At least one error. |
| LOOK | The tool can't tell. Check it by hand. It costs no points. |
| SKIP | Not checked, with the reason. It is never counted as passed. |

The report puts each fact in the labels beside what the page shows. The same fact in another normal form counts as the same: "(503) 555-0148" and "+1-503-555-0148", "$1,200" and "1200.00 USD", "St." and "Street", "1998-04-01" and "since 1998".

If the site refuses the tool (HTTP 403, for example), that's a warning. A firewall may block only this tool, so it isn't proof that AI crawlers are blocked. Ask your web host.

### What it can't catch

- Whether a fact is true. It only compares the labels with the page.
- Whether your host or firewall blocks AI crawlers.
- Words inside pictures, or text hidden by a style sheet.
- Two prices swapped between products on the same page. It looks for each price anywhere on the page.
- A fact in a description that says something different in other words.
- Labels in older formats (microdata and RDFa).
- Which version is right when two pages disagree about the company. It shows both.
- Problems on pages you didn't check.

## Levels

Levels build on each other. You reach a level only when that level and every level below it have no errors.

| Level | Name | Question |
|---|---|---|
| L0 | Reachable | Can machines get in? Page loads, answer crawlers are allowed in robots.txt, there's a sitemap, no noindex, and the text is there without JavaScript. |
| L1 | Described | Does the site say who the company is, and do the labels match the page? Valid JSON-LD, one identity node with an `@id`, real schema.org terms used on the right types, one connected graph, no contradictions, and every fact also on the visible page. |
| L2 | Identified | Can machines tell this company apart? sameAs links that work, valid Wikidata or LEI identifiers if present, and a "not to be confused with" sentence. |

Each check also gets a 0–10 score: 3 points off for each error and 1 for each warning. **The score counts errors. It doesn't predict citations, rankings or traffic.** That line is at the top of every report.

`llms.txt` is reported for information only. No AI company has said its crawlers read it, so it never changes the level.

## Build the snippet

Write the company's facts down once, in one file:

```bash
proof init facts.yaml
```

Fill it in (see [examples/facts.yaml](examples/facts.yaml)), then:

```bash
proof build facts.yaml -o snippet.html
```

The snippet has three parts that belong together on the page:

1. **A JSON-LD `@graph`** that uses only properties confirmed in schema.org 30.1: `parentOrganization` for locations, `hasOfferCatalog` for services and the services inside them, `disambiguatingDescription`, `additionalType` with Wikidata IDs for concepts, and `sameAs` for the company's own profiles only.
2. **The same facts in visible words**, including one "not to be confused with" sentence. AI tools read the visible text and skip facts that appear only in JSON-LD, so every fact in the JSON-LD is also in the paragraph. `proof check` on a page with the snippet passes the parity check.
3. **A credit line** to John Strozier, marked `rel="nofollow"`. Leave it out with `--no-credit`.

Before writing anything, `proof build` checks the fact file:
- every type is a real schema.org kind of Organization
- Wikidata IDs are Q numbers
- an LEI has valid check digits
- profiles aren't on the company's own site

It also prints what each Wikidata ID actually names, so a wrong number is caught before it's published. Use the company's own Wikidata item only if one already exists. Creating one just for this is treated as spam.

`--part jsonld` or `--part html` prints one part only.

## Test what the AI tools say

`proof test` asks the AI tools about the company, several times each, and scores every fact in the fact file as correct, wrong, missing or unsure.

```
cp .env.example .env    # then fill in your API keys (never committed)
proof test facts.yaml
```

It uses each company's official API with your own keys:

| Engine | Web search | Default model |
|---|---|---|
| OpenAI | on and off | `gpt-6.3-astra` |
| Anthropic | on and off | `claude-opus-5-5` |
| Perplexity | always on | `perplexity/sonar` |

To pick engines or models, run `proof settings` and edit `proof.local.yaml`. No consumer chat app is automated.

The questions come from the fact file: what the company does, where it is based, when it was founded, what it offers, and whether it is the same as each name it's confused with. Add your own under `questions:`.

Before any call is made, it prints how many calls the run will make and asks you to confirm. Each call is billed by its provider.

The older `proof test facts.yaml` path can still ask an automated judge when an Anthropic key is set. A test plan (`--config`) never uses that judge, and it does not use a backup model. A person fills in the accuracy column.

For each wrong fact, it fetches the pages the answer cited and labels where the error came from: the company's own site, a third party, or no source (the model's memory, when web search was off).

Results stay on your computer in `proof-runs/`:

- `answers.jsonl`: every raw answer, with the model that answered, the date, the web-search setting and the cited links
- `scores.jsonl`: one line per fact per answer
- `traces.jsonl`: where each wrong fact came from
- `report.md`: rates per fact, the range across engines, and the denominator (questions × repeats × engine settings)

To settle an unsure fact, change its label in `scores.jsonl`, then run `proof report <folder>`.

What the API says can differ from what people see in the ChatGPT, Claude or Perplexity apps. The report says so.

### Check a test plan without spending anything

A `prompts.yaml` file holds your own prompts, with the facts and sources you expect. Start from `cases/_template/prompts.yaml`. This shows the prompts, engines and number of calls. It sends nothing and needs no keys:

```
proof test --config cases/01-multi-location-service-area/prompts.yaml --dry-run
```

### Run a test plan

This one costs money. Copy the plan into its own folder, such as `runs/my-site-round-1/prompts.yaml`, commit it, then run:

```
proof test --config runs/my-site-round-1/prompts.yaml --label baseline-1 --max-calls 110
```

It prints the number of calls and an estimated cost, and starts only if you type `yes`. If the run needs more calls than `--max-calls`, or than `max_calls` in the file, it stops before sending anything.

| Engine | Model for test plans |
|---|---|
| OpenAI | `gpt-5.5-2026-04-23` |
| Anthropic | `claude-opus-5-6` |
| Perplexity | `perplexity/sonar` |

Web search is on for every call. The models are fixed so that runs can be compared; `proof.local.yaml` doesn't change them. No AI judge and no backup model are used.

Results are saved in `<plan folder>/<label>/` as they arrive:

- `results.json`: every answer, its links and its scores
- `results.csv`: one line per call, for a spreadsheet
- `raw/`: each reply as the API sent it, with your keys removed if they ever appear

Git ignores these label folders. A label is never reused or overwritten. If a run is interrupted, what was saved stays, marked `incomplete`; start again under another label, or rename the old folder.

### Compare before and after

This needs three runs of the same plan, in the same folder:

1. `--label baseline-1`, before any change.
2. `--label baseline-2`, at least 7 days later, still with no change. This shows how much answers drift on their own.
3. Make one change to the site. Write its date in `prompts.yaml` as `changed_at`.
4. Wait up to 21 days for proof that the AI crawlers saw it, such as a server log line. Write it in `prompts.yaml` as `seen_evidence`. If you don't find any, leave that field empty: any text there counts as evidence.
5. `--label after`, then:

```
proof compare --dir runs/my-site-round-1
```

It writes `report.md` in that folder, sends nothing and needs no keys. It never overwrites a report. You can try it on made-up data with `proof compare --dir tests/fixtures/compare-change`.

Each engine gets its own result, by the pass rule in `PREREGISTRATION.md`: `change`, `no change found`, `change not seen`, `model changed`, `inconclusive`, or `no data` when it gave no valid answers. The tool refuses to compare if a run is missing or incomplete, or if the test plan or scoring rules changed between runs.

### How answers are scored

Scoring only matches text and links, by the rules in `PREREGISTRATION.md`. No AI grades anything. Those rules leave five points open, and this is how the tool reads them:

1. **Several expected facts.** The answer must contain all of them to count as a `yes`. Each fact is also recorded on its own.
2. **Mentions.** These count only on `kind: unnamed` prompts. The answer counts if it contains any of the prompt's expected facts or the domain of any expected source. So on an unnamed prompt, make the business name the only expected fact.
3. **Exact wording.** The fact must appear in the answer word for word. Capital letters don't matter, curly and straight quotes and apostrophes count as the same, and so do hyphens, en dashes and em dashes. Nothing else is forgiven: "on site" doesn't match "on-site", and a misspelling is a miss. Saved answers keep their original characters.
4. **Citations.** An expected source that is only a domain matches any page on that domain or its subdomains. A full address matches only that page. The link must be one the API lists as a source. A web address that only appears in the answer's text doesn't count.
5. **No search ran.** These answers come from the model's memory. They are left out of the main `x of n` and counted in their own group.

A failed or empty answer is `no data`, never zero. The `accuracy` column is left empty for a person to fill in. Don't compare citation rates between engines: Perplexity counts every page its search returned, and the others count only pages the answer cites.

Prices for the estimate are in `src/ai_search_schema_markup_checker/prices.yaml`, with the date checked and a source for each.

### Keep your keys out of Git

Keys go in environment variables or in a `.env` file in the folder you run `proof` from. When both have a key, the environment variable is used. A key in `proof.local.yaml` still works, but only when neither of the others has one. The repo ignores both files. A pre-commit check blocks any commit that contains a key:

```
pip install pre-commit && pre-commit install
```

## What this cannot tell you

- Whether a fact is true. The check compares the labels with the page.
- Whether a change will raise citations, rankings or traffic. The score counts errors.
- What a person sees in the ChatGPT, Claude or Perplexity apps. The test uses the APIs.
- Whether one site's result proves a layer. One site is one case study.
- Problems on pages you did not check.

## The 15 layers

The catalog in [catalog/layers.yaml](catalog/layers.yaml) rates each layer two ways: Cited (do AI answers use this kind of source?) and Tested (did a controlled test show that adding it changed answers?). The pages are in [layers/](layers/). Candidates that are not in the catalog are in [layers/candidates.md](layers/candidates.md).

## About John Strozier

John Strozier offers paid consulting in this field. The tool and the library are free.

- Site: [johnstrozier.com](https://johnstrozier.com/?utm_source=github&utm_medium=readme)

AI coding tools helped write this code. John reviews what they write.

## What it checks against

- The schema.org vocabulary is pinned to release 30.1 and downloaded once on first run. Checks of saved files, and the tests, use the list of names in `catalog/schemaorg-terms.json` when that download is not there.
- Crawler names come from each vendor's own documentation.
- robots.txt is read as defined in RFC 9309.

Every check cites its source in the report.

## Licenses

- Code, including the command and the tests: [MIT](LICENSE-CODE), copyright John Strozier.
- Catalog, specification, hard-case library, layer pages and skill files: [CC BY 4.0](LICENSE-SPEC), with credit to John Strozier.
- `catalog/schemaorg-terms.json` is a list of names made from schema.org's vocabulary. schema.org licenses its schemas under the Creative Commons Attribution-ShareAlike License (version 3.0): https://schema.org/docs/terms.html
