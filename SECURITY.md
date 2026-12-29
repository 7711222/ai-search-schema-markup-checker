# Security and safety

What this tool blocks, what it can't, and what to do about the rest. We attacked it ourselves with made-up hostile pages, files and AI replies on 2026-12-29 and fixed what got through. Those attacks are now tests in [tests/test_safety.py](tests/test_safety.py). Nobody outside the project has reviewed its security yet.

## What it never does

- It never changes a website. It only reads pages and writes files on your computer.
- It never runs a page's code, and it never follows a site's links to find more pages.
- It never sends your files anywhere. Only `proof test` contacts AI companies, and it sends them only the questions, the answers and, when it scores answers, the facts.

## What it blocks

**Hostile web pages**

- A page can't make it open addresses on your own computer or network. Only the site you typed may be there, such as a test copy on localhost.
- A page can't aim it at someone else's site. It opens at most 20 profile links and 5 extra sitemaps for each page.
- Very large, very slow or endlessly redirecting pages are given up.
- Hidden terminal commands are removed from everything it prints.

**Hostile files**

- Code in a fact file or a page list is refused: HTML tags, script links, and YAML that runs or unfolds.
- `proof check-draft` refuses anything added to `snippet.html`, and any script, frame, image or hidden text in `visible.md`.

**Your keys and your money**

- API keys are read from your computer and sent only to the company they belong to. They are taken out of saved results and error messages.
- Paid runs ask first. More than 500 calls also needs `--max-calls` typed out, even with `--yes`.

## What it can't do

- **It can't know whether a fact is true.** `Draft OK` means the draft matches your fact file. If the file is wrong, the page will be wrong.
- **It can't judge new sentences.** It lists every reworded sentence, and a person must read each one before it goes live.
- **It can't stop a person from misusing it.** Someone could write a false fact file, or check a site that isn't theirs. With a list, it opens one address at a time with a one-second pause and gives its own name to the site. It reads robots.txt to report on it, but does not obey it.
- **It can't cap your bill in dollars.** Set a spending limit with each AI company before a paid run.
- **It can't protect an AI assistant you use beside it.** A web page can hold text written to fool an AI. Read what your assistant wrote.
- **AI scores can be fooled** by what an answer or a cited page says. Check them by hand.

## What we ask of you

- Check only sites you own, or sites whose owner said yes.
- Don't write facts about a business without its approval, and don't add ratings, reviews or licenses it doesn't have.
- Keep keys in `.env`. Never send that file to anyone.

## Found a hole?

[Report it privately on GitHub](https://github.com/7711222/ai-search-schema-markup-checker/security/advisories/new). Only John Strozier and the person reporting it can see it. Please don't post it in public until it's fixed. Send the steps and what happened, never a key or a client's private facts.
