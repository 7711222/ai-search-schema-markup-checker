from ai_search_schema_markup_checker.robots import parse


def test_named_group_beats_star():
    robots = parse("User-agent: *\nDisallow: /\n\nUser-agent: OAI-SearchBot\nAllow: /\n")
    assert robots.allowed("OAI-SearchBot", "/")
    assert not robots.allowed("PerplexityBot", "/")


def test_agent_match_is_case_insensitive():
    robots = parse("User-agent: gptbot\nDisallow: /\n")
    assert not robots.allowed("GPTBot", "/page")


def test_longest_match_wins_and_allow_wins_ties():
    robots = parse("User-agent: *\nDisallow: /private\nAllow: /private/public\nAllow: /x\nDisallow: /x\n")
    assert not robots.allowed("Bingbot", "/private/a")
    assert robots.allowed("Bingbot", "/private/public/a")
    assert robots.allowed("Bingbot", "/x")


def test_wildcards_and_end_anchor():
    robots = parse("User-agent: *\nDisallow: /*.pdf$\nDisallow: /tmp*/\n")
    assert not robots.allowed("Googlebot", "/files/a.pdf")
    assert robots.allowed("Googlebot", "/files/a.pdf?x=1")
    assert not robots.allowed("Googlebot", "/tmp1/a")


def test_empty_disallow_allows_everything():
    assert parse("User-agent: *\nDisallow:\n").allowed("ClaudeBot", "/")


def test_consecutive_user_agents_share_a_group():
    robots = parse("User-agent: GPTBot\nUser-agent: ClaudeBot\nDisallow: /\n")
    assert not robots.allowed("ClaudeBot", "/")
    assert not robots.allowed("GPTBot", "/")
    assert robots.allowed("Googlebot", "/")


def test_sitemaps_are_collected():
    assert parse("Sitemap: https://a.example/s.xml\n").sitemaps == ["https://a.example/s.xml"]
