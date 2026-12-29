"""Level 0, Reachable: can machines get in?"""

from __future__ import annotations

from . import robots as robotstxt
from .context import Context
from .fetch import Page
from .model import Check

# Crawlers that fetch pages to answer people's questions. Blocking these keeps the
# site out of AI answers and search results.
ANSWER_CRAWLERS = [
    "Googlebot",
    "Bingbot",
    "OAI-SearchBot",
    "ChatGPT-User",
    "Claude-SearchBot",
    "Claude-User",
    "PerplexityBot",
    "Perplexity-User",
]
# Crawlers that collect training data. Blocking them is a choice, not an error.
TRAINING_CRAWLERS = ["GPTBot", "ClaudeBot", "Google-Extended", "CCBot", "Applebot-Extended"]

CRAWLER_DOCS = [
    "https://www.rfc-editor.org/rfc/rfc9309",
    "https://platform.openai.com/docs/bots",
    "https://support.claude.com/en/articles/8896518-does-anthropic-crawl-data-from-the-web-and-how-can-site-owners-block-the-crawler",
    "https://docs.perplexity.ai/guides/bots",
    "https://developers.google.com/search/docs/crawling-indexing/overview-google-crawlers",
]


# Answers a firewall gives to a visitor it doesn't trust. They say nothing about how it treats AI crawlers.
BLOCK_STATUSES = (401, 403, 406, 429)
MAX_SITEMAPS = 5  # robots.txt can name any address, so a long list could be aimed at someone else's site
NEEDS_SITE = "This needs the live site, and a saved file can't show it."
NEEDS_PAGE = "The site wouldn't give this tool the page."
FIREWALL = ("whether your web host or firewall blocks AI crawlers. No outside tool can see that. "
            "Ask your host, or look for the crawlers' names in your server logs.")


def maybe_blocked(page: Page) -> bool:
    return page.status in BLOCK_STATUSES or page.headers.get("cf-mitigated", "").lower() == "challenge"


def run(ctx: Context) -> list[Check]:
    if ctx.offline:
        return [page_loads(ctx), crawler_access(ctx, None), sitemap(ctx, None), indexing_allowed(ctx),
                text_without_javascript(ctx), llms_txt(ctx)]
    checks = [page_loads(ctx)]
    if not ctx.page.ok:
        if maybe_blocked(ctx.page):
            robots = fetch_robots(ctx)
            checks += [crawler_access(ctx, robots), sitemap(ctx, robots), indexing_allowed(ctx), text_without_javascript(ctx),
                       llms_txt(ctx)]
        return checks
    robots = fetch_robots(ctx)
    checks += [
        crawler_access(ctx, robots),
        sitemap(ctx, robots),
        indexing_allowed(ctx),
        text_without_javascript(ctx),
        llms_txt(ctx),
    ]
    return checks


def page_loads(ctx: Context) -> Check:
    check = Check(
        "page-loads", 0, "The page loads",
        "A crawler that gets an error or a non-HTML response sees nothing.",
        ["https://www.rfc-editor.org/rfc/rfc9110#name-status-codes"],
        fix="Ask your web host or developer why the page doesn't open for a plain request.",
    )
    page = ctx.page
    if ctx.offline:
        check.skipped = NEEDS_SITE
    elif maybe_blocked(page):
        check.warning(
            f"The site refused this tool (HTTP {page.status}). This may be a firewall that blocks unknown tools, and only this one. "
            "It isn't proof that AI crawlers are blocked, but they could be."
        )
        check.fix = ("Ask your web host whether its firewall or bot protection blocks Googlebot, OAI-SearchBot, ChatGPT-User, "
                     "Claude-SearchBot and PerplexityBot. To check the page itself, save its HTML and use --html-file.")
    elif page.error:
        check.error(f"The page couldn't be fetched: {page.error}")
    elif not page.ok:
        check.error(f"The page answered with HTTP {page.status}.")
    elif "html" not in page.content_type.lower():
        check.error(f"The page isn't HTML (content type: {page.content_type or 'none'}).")
    else:
        check.summary = f"HTTP {page.status}" + (f", redirected to {page.url}" if page.url != ctx.url else "")
    return check


def fetch_robots(ctx: Context) -> tuple[robotstxt.Robots | None, str]:
    """The parsed file plus "", or plus a reason it couldn't be read. None means crawlers must assume full disallow."""
    page = ctx.fetcher.get(ctx.absolute("/robots.txt"))
    if page.ok:
        return robotstxt.parse(page.text), ""
    if maybe_blocked(page):
        return robotstxt.parse(""), f"HTTP {page.status}"
    if 400 <= page.status < 500:
        return robotstxt.parse(""), ""  # RFC 9309: a 4xx robots.txt means everything is allowed
    reason = (page.error or f"HTTP {page.status}") + (", tried twice" if page.tries > 1 else "")
    return None, reason


def crawler_access(ctx: Context, robots_and_reason) -> Check:
    check = Check(
        "crawler-access", 0, "robots.txt lets AI answer crawlers in",
        "robots.txt decides which crawlers may read the page. Blocking an answer crawler "
        "keeps the site out of that tool's answers.",
        CRAWLER_DOCS,
        fix="Remove the lines in robots.txt that block these crawlers, unless you mean to keep them out.",
        not_checked=FIREWALL,
    )
    if robots_and_reason is None:
        check.skipped = NEEDS_SITE
        return check
    robots, reason = robots_and_reason
    if robots is None:
        check.error(
            f"robots.txt couldn't be read ({reason}). Under RFC 9309 crawlers may then treat "
            "the whole site as blocked.", whole_site=True
        )
        return check
    if reason:
        check.warning(f"The site refused to show this tool its robots.txt ({reason}), so its rules couldn't be read. "
                      "This may be a block on this tool only.", whole_site=True)
        return check
    if maybe_blocked(ctx.page):
        check.warning("robots.txt says crawlers may read this page, but the site refused this tool. When the two disagree, "
                      "a firewall is the usual reason, and robots.txt can't show which crawlers it blocks.")
    blocked = [c for c in ANSWER_CRAWLERS if not robots.allowed(c, ctx.path)]
    for crawler in blocked:
        check.error(f"robots.txt blocks {crawler} from this page.")
    training_blocked = [c for c in TRAINING_CRAWLERS if not robots.allowed(c, ctx.path)]
    if training_blocked:
        check.info(
            "Training crawlers blocked (a choice, not an error): " + ", ".join(training_blocked) + "."
        )
    if blocked:
        check.findings = [f for f in check.findings if f.severity != "warning"]  # nothing disagrees when robots.txt blocks too
    else:
        check.summary = f"All {len(ANSWER_CRAWLERS)} answer crawlers may read this page."
    return check


def sitemap(ctx: Context, robots_and_reason) -> Check:
    check = Check(
        "sitemap", 0, "A sitemap exists",
        "A sitemap lists the pages a crawler should find, so none are missed.",
        ["https://www.sitemaps.org/protocol.html",
         "https://developers.google.com/search/docs/crawling-indexing/sitemaps/overview"],
        fix="Turn on the sitemap in your website builder or SEO plugin, and name its address in robots.txt.",
    )
    if robots_and_reason is None:
        check.skipped = NEEDS_SITE
        return check
    robots, _ = robots_and_reason
    refused = False
    candidates = robots.sitemaps[:MAX_SITEMAPS] if robots else []
    candidates.append(ctx.absolute("/sitemap.xml"))
    for url in dict.fromkeys(candidates):
        page = ctx.fetcher.get(url)
        if page.ok and ("<urlset" in page.text or "<sitemapindex" in page.text):
            check.summary = f"Found {url}"
            return check
        refused = refused or maybe_blocked(page)
    if refused:
        check.warning("The site refused to show this tool its sitemap. This may be a block on this tool only.")
        return check
    check.error("No sitemap found in robots.txt or at /sitemap.xml.")
    return check


def indexing_allowed(ctx: Context) -> Check:
    check = Check(
        "indexing-allowed", 0, "The page doesn't tell machines to stay away",
        "A noindex instruction tells search engines, and the AI answers built on them, to drop the page.",
        ["https://developers.google.com/search/docs/crawling-indexing/block-indexing"],
        fix="Turn off the \"noindex\" or \"hide from search engines\" setting for this page.",
    )
    if not ctx.page.ok:
        check.skipped = NEEDS_PAGE
        return check
    if ctx.offline:
        check.not_checked = "the X-Robots-Tag header, which can also say \"noindex\". A saved file doesn't include it."
    header = ctx.page.headers.get("x-robots-tag", "").lower()
    if "noindex" in header or "none" in header.split(","):
        check.error(f"The X-Robots-Tag header says: {header}")
    for meta in ctx.parsed.soup.find_all("meta"):
        name = (meta.get("name") or "").lower()
        content = (meta.get("content") or "").lower()
        if name in ("robots", "googlebot", "bingbot") and ("noindex" in content or "none" in content):
            check.error(f'A <meta name="{name}"> tag says: {content}')
    return check


def text_without_javascript(ctx: Context) -> Check:
    check = Check(
        "text-without-javascript", 0, "The page has its text without JavaScript",
        "AI crawlers don't run JavaScript. Text and structured data added by scripts are "
        "invisible to them.",
        ["https://vercel.com/blog/the-rise-of-the-ai-crawler"],
        fix="Ask your developer to have the server send the page's text in its HTML (server-side rendering).",
    )
    if not ctx.page.ok:
        check.skipped = NEEDS_PAGE
        return check
    words = len(ctx.parsed.visible_text.split())
    if words < 50 and ctx.parsed.script_count:
        check.error(
            f"Only {words} words are in the raw HTML. The text is probably added by JavaScript, "
            "so AI crawlers see an almost empty page."
        )
    else:
        check.summary = f"{words} word{'' if words == 1 else 's'} in the raw HTML."
    return check


def llms_txt(ctx: Context) -> Check:
    """Reported for information only. It never raises or lowers a level."""
    check = Check(
        "llms-txt", None, "llms.txt (information only)",
        "llms.txt is a proposed file for AI tools. No AI company has said its crawlers read it, and "
        "tests found no effect, so it doesn't count toward any level.",
        ["https://llmstxt.org/", "https://www.rebootonline.com/geo/llms-txt-experiment/",
         "https://www.seerinteractive.com/insights/llms.txt-vs-ai-info-page"],
    )
    if ctx.offline:
        check.skipped = NEEDS_SITE
        return check
    page = ctx.fetcher.get(ctx.absolute("/llms.txt"))
    found = page.ok and "html" not in page.content_type.lower()
    check.summary = "Present." if found else "Not present."
    check.info(("Found" if found else "No") + " /llms.txt. There's no evidence AI companies read it; it doesn't affect the level.")
    return check
