"""The `proof` command."""

from __future__ import annotations

import argparse
import builtins
import os
import sys
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import httpx
from bs4 import UnicodeDammit

from . import __version__, build, described, facts as factfile, identified, reachable, report, same_company, vocab
from . import settings as settings_mod
from .context import Context
from .fetch import HttpFetcher
from .model import Check, Result
from .safety import plain


def print(*parts, **options) -> None:
    """Pages and files written by others end up on the screen, so everything printed here is cleaned first."""
    builtins.print(*(plain(str(part)) for part in parts), **options)


def check(url: str, fetcher, vocabulary: vocab.Vocab, lookups: bool = True) -> Result:
    if "://" not in url:
        url = "https://" + url
    ctx = Context.build(url, fetcher, vocabulary, lookups)
    checks = reachable.run(ctx)
    if ctx.page.ok:
        checks += described.run(ctx)
        checks += identified.run(ctx)
    elif reachable.maybe_blocked(ctx.page):
        checks += [Check(f"level-{level}", level, title, "", [], skipped=reachable.NEEDS_PAGE)
                   for level, title in ((1, "All checks of the labels"), (2, "All checks of who the company is"))]
    return _result(ctx, url, checks)


def check_file(path: str, url: str, vocabulary: vocab.Vocab) -> Result:
    """Check a saved page without going online. Raises OSError or ValueError when the file can't be used."""
    raw = Path(path).read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = UnicodeDammit(raw).unicode_markup or ""
    if "<" not in text:
        raise ValueError("it has no HTML in it")
    if url and "://" not in url:
        url = "https://" + url
    ctx = Context.from_file(text, url, vocabulary)
    if url:
        address = f"The address {url} is the one you gave."
    elif ctx.origin:
        address = f"The address {ctx.url} comes from the page's own code (its canonical link)."
    else:
        address = "The page's address is unknown. Give it after the command to check that the labels name this site."
    result = _result(ctx, f"{ctx.url} (saved file {Path(path).name})" if ctx.origin else f"saved file {Path(path).name}",
                     reachable.run(ctx) + described.run(ctx) + identified.run(ctx))
    result.offline = True
    result.notes = [
        f"This check read a saved file and opened nothing online. {address}",
        "A page saved with a browser's Save command can include text and labels that JavaScript added, which AI crawlers don't see. "
        "Save the page's source instead (View Source, or curl -o page.html <address>).",
    ]
    return result


def _result(ctx: Context, url: str, checks: list[Check]) -> Result:
    return Result(
        url=url,
        final_url=ctx.page.url,
        checked_at=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        tool_version=__version__,
        vocab_version=ctx.vocab.version,
        checks=checks,
        companies=same_company.entries(ctx),
    )


def load_vocab(path: str | None) -> vocab.Vocab:
    target = Path(path) if path else vocab.default_cache_path()
    if not target.exists():
        if path:
            raise SystemExit(f"Vocabulary file not found: {target}")
        print(f"Downloading schema.org {vocab.VERSION} vocabulary (one time) ...", file=sys.stderr)
        try:
            response = httpx.get(vocab.URL, follow_redirects=True, timeout=60)
            response.raise_for_status()
        except httpx.HTTPError:
            print("Couldn't download it. Using the shorter list built into this tool.", file=sys.stderr)
            return vocab.Vocab.load(vocab.bundled_path())
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(response.content)
    return vocab.Vocab.load(target)


# Commands that are listed in --help but not built yet, with the BUILD-PLAN.md step that builds each one.
PLANNED = {
}


def _utf8_output() -> None:
    """Write as UTF-8 where the screen or file would otherwise refuse a character.

    Before Python 3.15, Windows gives saved or piped output an old encoding that can't hold most non-English
    text, so a page with such text ended the run with an error. Python 3.15 writes UTF-8 by default, and this
    does the same on older versions. An encoding the user chose with PYTHONIOENCODING is left alone.
    """
    if os.environ.get("PYTHONIOENCODING"):
        return
    for stream in (sys.stdout, sys.stderr):
        encoding = (getattr(stream, "encoding", None) or "").lower().replace("-", "").replace("_", "")
        if encoding != "utf8" and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    _utf8_output()
    try:
        return _main(argv)
    except RecursionError:
        print("Stopped: a page or file is nested too deeply to read.", file=sys.stderr)
        return 2


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="proof", description="Find the errors in what a site tells machines about the company behind it.")
    parser.add_argument("--version", action="version", version=f"ai-search-schema-markup-checker {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("check", help="Check one page, or a list of pages, the way an AI crawler reads them.",
                         description="Check one page, or only the pages in a list. It never follows links or adds pages by itself.")
    run.add_argument("url", nargs="?", help="The page's address. With --html-file: optional, and never opened.")
    run.add_argument("--html-file", help="Check a saved page instead. Works offline, and says which checks it had to skip.")
    run.add_argument("--urls", metavar="FILE.csv", help="Check only the pages in this list: a CSV file with a url column.")
    run.add_argument("--section", metavar="/PATH/", help="With --urls: only the listed pages under this path, such as /locations/.")
    run.add_argument("--site", metavar="ADDRESS", help="With --urls: the website's address, if the list has paths like /about/.")
    run.add_argument("--format", choices=["text", "json", "markdown"], default="text",
                     help="Format of the report. With --urls: of each page's report; the summary is always plain text.")
    run.add_argument("--output", "-o", help="Write the report to this file. With --urls: a new folder for the summary and every page's "
                                            "report (default: a new folder in check-reports).")
    run.add_argument("--verbose", "-v", action="store_true", help="Show passing details and notes.")
    run.add_argument("--no-lookups", action="store_true", help="Don't fetch sameAs links, Wikidata or GLEIF.")
    run.add_argument("--vocab", help="Path to a schema.org vocabulary file (JSON-LD).")
    make = sub.add_parser("build", help="Turn a fact file into JSON-LD plus the same facts in visible words.")
    make.add_argument("facts", nargs="?", help="Path to the fact file (YAML).")
    make.add_argument("--facts", dest="facts_file", help="With --page: the site-plan fact file.")
    make.add_argument("--page", help="With --facts: the page path to build, such as /locations/northtown/.")
    make.add_argument("--plan", help="With --page: a schema-plan.yaml, to add breadcrumbs.")
    make.add_argument("--case", help="With --page: the hard case this page follows.")
    make.add_argument("--out", help="With --page: a new folder for the page files.")
    make.add_argument("--output", "-o", help="Write the snippet to this file.")
    make.add_argument("--part", choices=["all", "jsonld", "html"], default="all",
                      help="all (default), only the JSON-LD block, or only the visible paragraph.")
    make.add_argument("--no-credit", action="store_true", help="Leave out the credit line.")
    make.add_argument("--no-lookups", action="store_true", help="Don't look up Wikidata labels.")
    make.add_argument("--vocab", help="Path to a schema.org vocabulary file (JSON-LD).")
    start = sub.add_parser("init", help="Write a starter fact file.")
    start.add_argument("path", nargs="?", default="facts.yaml")
    ask_ = sub.add_parser("test", help="Ask the AI tools about the company and score every fact.")
    ask_.add_argument("facts", nargs="?", help="Path to the fact file (YAML).")
    ask_.add_argument("--config", help="A test plan with its own prompts (prompts.yaml), instead of a fact file.")
    ask_.add_argument("--dry-run", action="store_true", help="With --config: show the plan. Sends nothing and needs no keys.")
    ask_.add_argument("--label", help="With --config: name of this run, such as baseline-1, baseline-2 or after.")
    ask_.add_argument("--max-calls", type=int, help="Refuse to start if the run needs more calls than this.")
    ask_.add_argument("--settings", help=f"Settings file with engines and keys (default: {settings_mod.SETTINGS_FILE}).")
    ask_.add_argument("--repeats", type=int, help="Times each question is asked per engine setting (default 3).")
    ask_.add_argument("--engines", help="Only these engines, comma-separated: " + ",".join(settings_mod.PROVIDERS) + ".")
    ask_.add_argument("--out", help="Folder for results (default: proof-runs, or with --config the test plan's own folder).")
    ask_.add_argument("--yes", action="store_true", help="Don't ask before spending API calls.")
    ask_.add_argument("--vocab", help="Path to a schema.org vocabulary file (JSON-LD).")
    rep = sub.add_parser("report", help="Rebuild the report for a test run folder.")
    rep.add_argument("folder")
    comp = sub.add_parser("compare", help="Compare test runs from before and after a change.")
    comp.add_argument("--dir", required=True, help="Run folder that holds baseline-1, baseline-2 and after.")
    comp.add_argument("--output", "-o", help="Write the report to this file (default: report.md in the run folder).")
    plan = sub.add_parser("bible", aliases=["plan"], help="Plan the schema for a whole site from a URL list and a fact file. No network.")
    plan.add_argument("--urls", required=True, help="CSV file with the columns url, parent_url, page_type, keyword.")
    plan.add_argument("--facts", required=True, help="Fact file in the format of examples/facts.example.yaml.")
    plan.add_argument("--out", required=True, help="New folder for schema-plan.yaml and schema-plan.md.")
    conf = sub.add_parser("settings", help=f"Write a starter {settings_mod.SETTINGS_FILE} to choose engines and models.")
    conf.add_argument("path", nargs="?", default=settings_mod.SETTINGS_FILE)
    draft = sub.add_parser("check-draft", help="Check a built page's local files. No network.")
    draft.add_argument("--dir", required=True, help="Folder written by proof build --page.")
    draft.add_argument("--facts", required=True, help="The fact file the page was built from.")
    for name, (step, aliases, text) in PLANNED.items():
        sub.add_parser(name, aliases=aliases, help=f"{text} (Not built yet.)").set_defaults(planned_step=step)
    args, extra = parser.parse_known_args(argv)

    if hasattr(args, "planned_step"):
        print(f"`proof {args.command}` isn't built yet. It comes in BUILD-PLAN.md Step {args.planned_step}. "
              "Nothing was read, written or sent.", file=sys.stderr)
        return 2
    if extra:
        parser.error(f"unrecognized arguments: {' '.join(extra)}")

    if args.command == "test":
        if bool(args.config) == bool(args.facts):
            ask_.error("give either a fact file or --config <prompts.yaml>.")
        if args.config and (args.engines or args.repeats):
            ask_.error("--engines and --repeats don't apply to --config. Set providers and runs_per_prompt in that file.")
        if args.config:
            if not (args.label or args.dry_run):
                ask_.error("name this run with --label, such as --label baseline-1, or add --dry-run.")
            return test_config_command(args, env_file=settings_mod.ENV_FILE)
        if args.dry_run or args.label:
            ask_.error("--dry-run and --label work with --config <prompts.yaml>.")
        return run_test_command(args, env_file=settings_mod.ENV_FILE)
    if args.command == "report":
        from .results_report import write_report
        print(f"Wrote {write_report(Path(args.folder))}", file=sys.stderr)
        return 0
    if args.command == "compare":
        return compare_command(args)
    if args.command == "settings":
        if settings_mod.write_template(args.path, settings_mod.V1_TEMPLATE):
            print(f"Wrote {args.path} (readable only by you). Git ignores it. Put your keys in {settings_mod.ENV_FILE} "
                  "(copy .env.example) or in environment variables.", file=sys.stderr)
            return 0
        print(f"{args.path} already exists; not overwriting it.", file=sys.stderr)
        return 2

    if args.command in ("bible", "plan"):
        return bible_command(args)
    if args.command == "check-draft":
        return check_draft_command(args)
    if args.command == "init":
        return init(args.path)
    if args.command == "build":
        return build_command(args)

    if args.urls:
        if args.url or args.html_file:
            run.error("--urls checks a list, so don't give a page or --html-file too. The website's address goes after --site.")
        return check_list_command(args)
    if args.section or args.site:
        run.error("--section and --site only work with --urls.")
    if args.html_file:
        try:
            result = check_file(args.html_file, args.url or "", load_vocab(args.vocab or str(vocab.bundled_path())))
        except (OSError, ValueError) as exc:
            print(f"Couldn't read {args.html_file}: {getattr(exc, 'strerror', None) or exc}.", file=sys.stderr)
            return 2
    elif not args.url:
        run.error("give a page address, or a saved page with --html-file.")
    else:
        vocabulary = load_vocab(args.vocab)
        fetcher = HttpFetcher(own=args.url)
        try:
            result = check(args.url, fetcher, vocabulary, lookups=not args.no_lookups)
        finally:
            fetcher.close()
    rendered = _render(result, args)
    if args.output:
        Path(args.output).write_text(rendered + "\n", encoding="utf-8")
        print(f"Wrote {args.output}", file=sys.stderr)
    else:
        print(rendered)
    if result.error_count:
        return 1
    return 2 if any(c.id == "page-loads" and c.warnings for c in result.checks) else 0  # 2: the site refused, so nothing was checked


def _render(result: Result, args) -> str:
    return plain({
        "text": lambda: report.to_text(result, args.verbose),
        "json": lambda: report.to_json(result),
        "markdown": lambda: report.to_markdown(result),
    }[args.format]())


def check_list_command(args) -> int:
    from . import csv_reader, page_list

    def say(text: str) -> None:
        print(text, file=sys.stderr, flush=True)

    def save(result: Result, stem: Path) -> str:
        target = stem.with_name(stem.name + {"text": ".txt", "json": ".json", "markdown": ".md"}[args.format])
        with open(target, "x", encoding="utf-8", errors="replace") as handle:
            handle.write(_render(result, args) + "\n")
        return target.name

    try:
        todo = page_list.plan(csv_reader.read_pages(args.urls), args.site or "", args.section or "")
        vocabulary = load_vocab(args.vocab)
        folder = page_list.new_folder(todo.site, args.output)
    except csv_reader.ListError as exc:
        say(str(exc))
        return 2
    except OSError as exc:
        say(f"Couldn't create the folder for the reports ({exc.strerror}). Nothing was checked.")
        return 2
    for note in todo.notes:
        say(f"Note: {note}")
    count = len(todo.urls)
    say(f"Checking {count} page{'' if count == 1 else 's'} on {todo.site}, one at a time with a {page_list.PAUSE:g}-second pause. "
        + (f"The pauses alone take about {round(count * page_list.PAUSE / 60)} minutes. " if count * page_list.PAUSE >= 90 else "")
        + "Press Ctrl-C to stop and keep what's done.")
    source = HttpFetcher(keep=False, own=todo.urls[0])
    fetcher = page_list.PoliteFetcher(source, page_list.PAUSE)
    chosen = args.urls + (f", section {args.section}" if args.section else "")
    try:
        done = page_list.run(todo, folder, fetcher, lambda url: check(url, fetcher, vocabulary, lookups=not args.no_lookups), save, say)
        (folder / "summary.txt").write_text(plain(page_list.summary(done, chosen)) + "\n", encoding="utf-8")
    except OSError as exc:
        say(f"Couldn't save a report in {folder} ({exc.strerror}), so the run stopped. The reports saved so far are still there.")
        return 2
    finally:
        source.close()
    print("\n" + page_list.summary(done, chosen, page_list.ON_SCREEN))
    print(f"\nThis summary, in full: {folder / 'summary.txt'}")
    if any(o.result and o.result.error_count for o in done.outcomes) or any(f.severity == "error" for f in done.same_company()[0]):
        return 1
    return 2 if done.having(page_list.NOT_CHECKED) else 0


def init(path: str) -> int:
    target = Path(path)
    if target.exists():
        print(f"{target} already exists; not overwriting it.", file=sys.stderr)
        return 2
    target.write_text(EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
    print(f"Wrote {target}. Fill it in, then run: proof build {target}", file=sys.stderr)
    return 0


def bible_command(args) -> int:
    from .bible import PlanError, write_plan
    try:
        pages, entities, cases, questions = write_plan(args.urls, args.facts, args.out)
    except PlanError as exc:
        print("The plan was not written:", file=sys.stderr)
        for problem in exc.problems:
            print(f"  - {problem}", file=sys.stderr)
        return 2
    print(f"Plan written: {pages} pages, {entities} entities.")
    print("Hard cases found: " + (", ".join(cases) if cases else "none"))
    print(f"Open questions for the owner: {questions}")
    return 0


def check_draft_command(args) -> int:
    from .checkdraft import DraftError, check_draft
    try:
        reworded = check_draft(args.dir, args.facts)
    except DraftError as exc:
        print("Draft not OK:", file=sys.stderr)
        for problem in exc.problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1
    print("Draft OK")
    if reworded:
        print("A person must read these. The tool did not write them and can't tell whether they are true:")
        for sentence in reworded:
            print(f"  - {sentence}")
    return 0


def build_command(args) -> int:
    if args.page:
        from .build import PageError, write_page
        facts_path = args.facts_file or args.facts
        if not facts_path or not args.out:
            print("Building a page needs --facts, --page and --out.", file=sys.stderr)
            return 2
        try:
            print(write_page(facts_path, args.page, args.out, args.plan, args.case))
        except PageError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        except factfile.FactError as exc:
            print("The fact file needs fixing:", file=sys.stderr)
            for problem in exc.problems:
                print(f"  - {problem}", file=sys.stderr)
            return 2
        return 0
    if not args.facts:
        print("Give a fact file.", file=sys.stderr)
        return 2
    vocabulary = load_vocab(args.vocab)
    try:
        facts = factfile.load(args.facts, vocabulary)
    except FileNotFoundError:
        print(f"Fact file not found: {args.facts}", file=sys.stderr)
        return 2
    except factfile.FactError as exc:
        print("The fact file needs fixing:", file=sys.stderr)
        for problem in exc.problems:
            print(f"  - {problem}", file=sys.stderr)
        return 2
    if not args.no_lookups:
        report_wikidata_labels(facts)
    if args.part == "jsonld":
        out = build.jsonld_script(facts) + "\n"
    elif args.part == "html":
        out = build.paragraph(facts) + ("\n" + build.credit() if not args.no_credit else "") + "\n"
    else:
        out = build.snippet(facts, with_credit=not args.no_credit)
    if args.output:
        Path(args.output).write_text(out, encoding="utf-8")
        print(f"Wrote {args.output}", file=sys.stderr)
    else:
        sys.stdout.write(plain(out))
    return 0


ANSWER_TIMEOUT = 300.0  # seconds; an answer that needs several searches is slow, and a timed-out one may still be billed


def test_config_command(args, http=None, anthropic_client=None, env_file=None) -> int:
    from . import config

    try:
        plan = config.load(args.config)
    except (FileNotFoundError, IsADirectoryError):
        print(f"Test plan not found: {args.config}", file=sys.stderr)
        return 2
    except config.ConfigError as exc:
        print("The test plan needs fixing:", file=sys.stderr)
        for problem in exc.problems:
            print(f"  - {problem}", file=sys.stderr)
        return 2
    if args.dry_run:
        print(config.dry_run_text(plan, args.config, args.max_calls))
        return 0

    # Imported here so a dry run can't reach any of it.
    from . import cost, engines, runner, score
    from .compare import PHASES

    def say(text: str) -> None:
        print(text, file=sys.stderr)

    if not config.ID.fullmatch(args.label):
        say("--label must use lowercase letters, numbers and hyphens, such as baseline-1. No calls made.")
        return 2
    root = Path(args.out) if args.out else Path(args.config).parent
    if os.path.lexists(root / args.label):
        say(f"The label {args.label} is already used: {root / args.label}\n"
            "Saved runs are never overwritten. Choose another label, or rename that folder. No calls made.")
        return 2
    say(config.planned_text(plan))
    models = {name: settings_mod.PLAN_MODELS[name] for name in plan.providers}
    estimate = cost.estimate(models, plan.planned_calls // len(plan.providers))
    say(cost.estimate_text(estimate))
    refusal = config.over_limit(plan, args.max_calls)
    if refusal:
        say(f"{refusal} No calls made.")
        return 2
    conf = settings_mod.load(args.settings, env_file=env_file)
    for warning in conf.warnings:
        say(f"Warning: {warning}")
    missing = [name for name in plan.providers if not conf.engines[name].enabled]
    if missing:
        say(f"No key for {', '.join(missing)}, or turned off in {settings_mod.SETTINGS_FILE}. Add the key to "
            f"{settings_mod.ENV_FILE}, or take the provider out of the test plan. No calls made.")
        return 2
    if args.label not in PHASES:
        say(f"Note: `proof compare` will only read runs labeled {', '.join(PHASES)}.")
    say(f"Results will be saved in {root / args.label}")
    if not args.yes:
        if not sys.stdin.isatty():
            say("Not running: add --yes to confirm the calls. No calls made.")
            return 2
        try:
            typed = input("Type yes to start: ")
        except (EOFError, KeyboardInterrupt):
            typed = ""
        if typed.strip() != "yes":
            say("Stopped. No calls made.")
            return 1
    ready = {name: replace(conf.engines[name], model=models[name]) for name in plan.providers}
    secrets = [e.api_key for e in conf.engines.values()] + [os.environ.get("ANTHROPIC_AUTH_TOKEN", "")]
    if anthropic_client is None and "anthropic" in ready:
        anthropic_client = engines.anthropic_client(ready["anthropic"].api_key)
    own_http = http is None
    http = http or httpx.Client(timeout=ANSWER_TIMEOUT)
    try:
        folder, stopped = runner.run_prompts(plan, ready, root, args.label, estimate, secrets, http, anthropic_client, say)
    except OSError as exc:  # failed calls are recorded, not raised, so this is the folder itself
        say(f"Couldn't create {root / args.label} ({exc.strerror}). No calls made.")
        return 2
    finally:
        if own_http:
            http.close()
    print(score.summary_text(folder.summary()))
    if stopped:
        say(f"INCOMPLETE RUN: {stopped}. {len(folder.rows)} of {plan.planned_calls} calls are saved in {folder.path}. "
            "Don't use it for a comparison. To start again, choose another label, or rename that folder first.")
        return 1
    say(f"Done. {len(folder.rows)} of {plan.planned_calls} calls are saved in {folder.path}")
    return 0


def compare_command(args) -> int:
    from . import compare

    def say(text: str) -> None:
        print(text, file=sys.stderr)

    folder = Path(args.dir)
    target = Path(args.output) if args.output else folder / "report.md"
    try:
        comparison = compare.load(folder)
    except compare.CompareError as exc:
        say("These runs can't be compared:")
        for problem in exc.problems:
            say(f"  - {problem}")
        say("No report was written.")
        return 2
    text = report.comparison_to_markdown(comparison)
    try:
        with target.open("x", encoding="utf-8") as f:
            f.write(text)
    except FileExistsError:
        say(f"{target} already exists; not overwriting it. Rename it, or choose another file with --output.")
        return 2
    except OSError as exc:
        say(f"Couldn't write {target} ({exc.strerror}).")
        return 2
    for engine in comparison.engines:
        print(f"{engine.name}: {engine.outcome}")
    for warning in comparison.warnings:
        say(f"Check: {warning}")
    say(f"Wrote {target}")
    return 0


def run_test_command(args, http=None, anthropic_client=None, judge_client=None, fetcher=None, env_file=None) -> int:
    from . import engines, runner

    vocabulary = load_vocab(args.vocab)
    try:
        facts = factfile.load(args.facts, vocabulary)
    except FileNotFoundError:
        print(f"Fact file not found: {args.facts}", file=sys.stderr)
        return 2
    except factfile.FactError as exc:
        print("The fact file needs fixing:", file=sys.stderr)
        for problem in exc.problems:
            print(f"  - {problem}", file=sys.stderr)
        return 2
    conf = settings_mod.load(args.settings, env_file=env_file)
    for warning in conf.warnings:
        print(f"Warning: {warning}", file=sys.stderr)
    active = [e for e in conf.active() if e.name in settings_mod.PROVIDERS]
    if args.engines:
        wanted = {e.strip() for e in args.engines.split(",")}
        unknown = sorted(wanted - set(settings_mod.PROVIDERS))
        if unknown:
            print(f"Not an engine in this version: {', '.join(unknown)}. Choose from {', '.join(settings_mod.PROVIDERS)}.",
                  file=sys.stderr)
            return 2
        active = [e for e in active if e.name in wanted]
    if not active:
        print("No engine has a key. Copy .env.example to .env and fill in at least one key, or set OPENAI_API_KEY, "
              "ANTHROPIC_API_KEY or PERPLEXITY_API_KEY.", file=sys.stderr)
        return 2
    repeats = args.repeats or conf.repeats
    scored, questions, configs, calls = runner.plan(facts, active, repeats)
    anthropic_engine = conf.engines["anthropic"]
    if judge_client is None and anthropic_engine.enabled:
        judge_client = engines.anthropic_client(anthropic_engine.api_key)
    if anthropic_client is None and any(c.engine.name == "anthropic" for c in configs):
        anthropic_client = judge_client or engines.anthropic_client(anthropic_engine.api_key)
    print(runner.estimate_text(questions, configs, repeats, judge_client is not None), file=sys.stderr)
    most = calls * 2 if judge_client else calls  # each answer can need one judge call
    from .config import too_many
    if too_many(most, getattr(args, "max_calls", None)):
        print(f"{too_many(most, None)} No calls made.", file=sys.stderr)
        return 2
    if getattr(args, "max_calls", None) is not None and most > args.max_calls:
        print(f"Planned calls ({most}) exceed --max-calls ({args.max_calls}). No calls made.", file=sys.stderr)
        return 2
    if not args.yes:
        if not sys.stdin.isatty():
            print("Not running: add --yes to confirm the calls.", file=sys.stderr)
            return 2
        if input("Run it? [y/N] ").strip().lower() not in ("y", "yes"):
            print("Stopped. Nothing was sent.", file=sys.stderr)
            return 1
    fetcher = fetcher or HttpFetcher()
    try:
        folder = runner.run(facts, args.facts, configs, questions, scored, repeats, Path(args.out or "proof-runs"), fetcher,
                            judge_client=judge_client, judge_model=conf.judge_model, http=http,
                            anthropic_client=anthropic_client, progress=lambda m: print(m, file=sys.stderr))
    finally:
        if hasattr(fetcher, "close"):
            fetcher.close()
    print(f"Done. Results and report in {folder}", file=sys.stderr)
    return 0


def wikidata_ids(facts) -> list[str]:
    ids = list(facts.concepts) + ([facts.wikidata] if facts.wikidata else [])
    stack = list(facts.offerings)
    while stack:
        offering = stack.pop(0)
        if offering.concept:
            ids.append(offering.concept)
        stack.extend(offering.includes)
    return list(dict.fromkeys(ids))


def report_wikidata_labels(facts) -> None:
    """Print what each Wikidata ID actually names, so a wrong number is caught before publishing."""
    ids = wikidata_ids(facts)
    if not ids:
        return
    print("Check that each Wikidata ID names what you meant:", file=sys.stderr)
    fetcher = HttpFetcher()
    try:
        for qid in ids:
            page = fetcher.get(identified.WIKIDATA_API.format(qid=qid))
            labels = identified._wikidata_labels(page.text, qid) if page.ok else None
            label = _english_label(page.text) if labels else None
            shown = label or ("not found" if page.status in identified.GONE else "couldn't check")
            print(f"  {qid} = {shown}", file=sys.stderr)
    finally:
        fetcher.close()


def _english_label(text: str) -> str | None:
    import json
    try:
        entity = next(iter(json.loads(text)["entities"].values()))
        return entity["labels"]["en"]["value"]
    except (ValueError, KeyError, StopIteration, TypeError):
        return None


EXAMPLE = Path(__file__).parent / "example_facts.yaml"


if __name__ == "__main__":
    sys.exit(main())
