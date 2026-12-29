"""Parity: every fact in the labels must also be on the visible page, and say the same thing.

Tests found AI tools read the visible text and skip facts that appear only in JSON-LD
(searchVIU, Dec 2025; a two-page test reported by Search Engine Roundtable, Sep 2025).

A fact can be written many normal ways, so each kind of fact has its own comparison. When a comparison can't
tell, the result is "check by hand", which is never counted as an error.
"""

from __future__ import annotations

import html
import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal
from functools import cached_property

from .context import Context
from .matching import same_marks
from .model import DIFFERENT, HAND, MISSING, SAME, Check, Fact
from .page import text_values, types_of, values
from .vocab import short

SOURCES = [
    "https://www.searchviu.com/en/schema-markup-and-ai-in-2025-what-chatgpt-claude-perplexity-gemini-really-see/",
    "https://www.seroundtable.com/structured-data-schema-ai-search-visibility-40099.html",
    "https://developers.google.com/search/docs/appearance/structured-data/sd-policies",
]

IDENTITY_FIELDS = ("name", "legalName", "alternateName", "telephone", "email", "foundingDate")
ADDRESS_FIELDS = ("streetAddress", "addressLocality", "addressRegion", "postalCode")
PRICE_FIELDS = ("price", "minPrice", "maxPrice", "lowPrice", "highPrice")
ID_FIELDS = ("taxID", "vatID", "duns", "naics")
PLAIN_NAMES = {
    "name": "name", "legalName": "legal name", "alternateName": "other name", "telephone": "phone number",
    "email": "email address", "foundingDate": "founding date", "streetAddress": "street address",
    "addressLocality": "city", "addressRegion": "state or region", "postalCode": "postal code", "price": "price",
    "minPrice": "lowest price", "maxPrice": "highest price", "lowPrice": "lowest price", "highPrice": "highest price",
    "parentOrganization": "parent company", "founder": "founder", "jobTitle": "job title", "areaServed": "area served",
    "Service or Product name": "service or product", "hasOfferCatalog": "service or product", "makesOffer": "service or product", "identifier": "ID or license number",
    "hasCredential": "license or credential", "taxID": "tax ID", "vatID": "VAT ID", "duns": "D-U-N-S number",
    "naics": "NAICS code",
}

US_STATES = {
    "al": "alabama", "ak": "alaska", "az": "arizona", "ar": "arkansas", "ca": "california",
    "co": "colorado", "ct": "connecticut", "de": "delaware", "fl": "florida", "ga": "georgia",
    "hi": "hawaii", "id": "idaho", "il": "illinois", "in": "indiana", "ia": "iowa", "ks": "kansas",
    "ky": "kentucky", "la": "louisiana", "me": "maine", "md": "maryland", "ma": "massachusetts",
    "mi": "michigan", "mn": "minnesota", "ms": "mississippi", "mo": "missouri", "mt": "montana",
    "ne": "nebraska", "nv": "nevada", "nh": "new hampshire", "nj": "new jersey", "nm": "new mexico",
    "ny": "new york", "nc": "north carolina", "nd": "north dakota", "oh": "ohio", "ok": "oklahoma",
    "or": "oregon", "pa": "pennsylvania", "ri": "rhode island", "sc": "south carolina",
    "sd": "south dakota", "tn": "tennessee", "tx": "texas", "ut": "utah", "vt": "vermont",
    "va": "virginia", "wa": "washington", "wv": "west virginia", "wi": "wisconsin", "wy": "wyoming",
    "dc": "district of columbia",
}
STREET_WORDS = {
    "street": "st", "avenue": "ave", "road": "rd", "boulevard": "blvd", "drive": "dr", "lane": "ln",
    "court": "ct", "place": "pl", "suite": "ste", "highway": "hwy", "parkway": "pkwy", "square": "sq",
    "north": "n", "south": "s", "east": "e", "west": "w", "building": "bldg", "floor": "fl",
    "northeast": "ne", "northwest": "nw", "southeast": "se", "southwest": "sw", "apartment": "apt",
    "first": "1st", "second": "2nd", "third": "3rd", "fourth": "4th", "fifth": "5th", "sixth": "6th",
    "seventh": "7th", "eighth": "8th", "ninth": "9th", "tenth": "10th",
}
COMPANY_WORDS = {"incorporated": "inc", "corporation": "corp", "company": "co", "limited": "ltd"}
COMPANY_ENDINGS = {"inc", "corp", "co", "ltd", "llc", "llp", "lp", "plc", "gmbh", "pllc", "pc"}
PLACE_WORDS = {"saint": "st", "fort": "ft", "mount": "mt"}
WORD_MAPS = {"street": STREET_WORDS, "name": COMPANY_WORDS, "place": PLACE_WORDS}

SEP = r"[\s().\-\u2010-\u2015\u00b7/]*"  # what people put between the digits of a phone number
KEYPAD = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "22233344455566677778889999")
ONE_DIGIT_CODES = ("1", "7")
TWO_DIGIT_CODES = {"20", "27", "30", "31", "32", "33", "34", "36", "39", "40", "41", "43", "44", "45", "46", "47", "48", "49",
                   "51", "52", "53", "54", "55", "56", "57", "58", "60", "61", "62", "63", "64", "65", "66", "81", "82", "84",
                   "86", "90", "91", "92", "93", "94", "95", "98"}
US_PHONE = re.compile(rf"(?<![\d])(?:\+?1{SEP})?\(?\d{{3}}\)?{SEP}\d{{3}}{SEP}\d{{4}}(?!\d)")
EMAIL = re.compile(r"(?<![\w.+\-])[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+")
FOUNDED = re.compile(r"\b(?:founded|established|est\.?|incorporated)(?!\w)[^.\d]{0,20}?((?:1[5-9]|20)\d\d)\b", re.I)
NO_SPACES = re.compile(r"[\u0e00-\u0eff\u2e80-\u9fff\uac00-\ud7af]")  # Thai, Chinese, Japanese and Korean run words together

AMOUNT = r"\d{1,3}(?:[,.'\u2019\u00a0\u202f]\d{3})+(?:[.,]\d{1,2})?(?!\d)|\d+(?:[.,]\d{1,2})?(?!\d)"
MONEY = (r"(?:US|CA|C|AU|A|NZ|HK|S)?\$|\u20ac|\u00a3|\u00a5|\u20b9|"
         r"\b(?:USD|EUR|GBP|CAD|AUD|NZD|HKD|SGD|MXN|JPY|CNY|INR|CHF|SEK|NOK|DKK|ZAR|BRL)\b")
PRICE = re.compile(
    rf"(?P<before>{MONEY})\s*(?P<a>{AMOUNT})(?:\s(?P<cents>\d\d)(?![\d,.]))?(?P<size>\s?k\b|\s?(?:thousand|million)\b)?"
    rf"(?:\s*(?:-|\u2013|\u2014|to)\s*(?P<b>{AMOUNT}))?"
    rf"|(?P<c>{AMOUNT})\s*(?P<after>{MONEY}|(?:dollars|euros?|pounds)\b)", re.I)
MONEY_CODES = {"\u20ac": {"EUR"}, "euro": {"EUR"}, "euros": {"EUR"}, "\u00a3": {"GBP"}, "pounds": {"GBP"},
               "\u00a5": {"JPY", "CNY"}, "\u20b9": {"INR"}, "us$": {"USD"}, "ca$": {"CAD"}, "c$": {"CAD"},
               "au$": {"AUD"}, "a$": {"AUD"}, "nz$": {"NZD"}, "hk$": {"HKD"}, "s$": {"SGD"}}
DOLLARS = {"USD", "CAD", "AUD", "NZD", "HKD", "SGD", "MXN"}


@dataclass(frozen=True)
class Claim:
    """One fact the labels state."""
    entity: str
    field: str
    value: str
    kind: str
    firm: bool = True      # False: wording varies too much to call a missing value an error
    currency: str = ""


@dataclass
class Match:
    result: str
    shown: str = ""
    note: str = ""
    bare_number: bool = False  # a price's number was found, but with no currency sign


def schema_matches_page(ctx: Context) -> Check:
    check = Check(
        "schema-matches-page", 1, "Every fact in the labels is also on the visible page",
        "AI tools read the visible text and skip facts that appear only in JSON-LD. A fact that "
        "lives only in the labels is a fact the AI never sees.",
        SOURCES,
        fix="Put each missing fact on the page in a plain sentence, with the same names and numbers as the labels. "
            "Where the two disagree, find out which is right and correct the other.",
    )
    claims = list(dict.fromkeys(facts(ctx)))
    page, whole, side = (PageText(t) for t in (ctx.parsed.shown_text, ctx.parsed.visible_text, ctx.parsed.side_text))
    main = ctx.main_identity()
    owner = _name(main) if main else ""
    matches = [page.find(c) for c in claims]
    streets = [m.shown for c, m in zip(claims, matches) if c.kind == "street" and m.shown]
    without_streets = PageText(re.sub("|".join(map(re.escape, streets)), " ", page.raw) if streets else page.raw)
    for i, (claim, match) in enumerate(zip(claims, matches)):
        if match.bare_number and streets:  # a street number isn't a price
            matches[i] = without_streets.find(claim)
    others = {kind: page.unclaimed(kind, [c for c in claims if c.kind == kind]) for kind in ("phone", "price", "email")}
    lost = {kind: sum(m.result == MISSING for c, m in zip(claims, matches) if c.kind == kind) for kind in others}
    located = {c.entity for c, m in zip(claims, matches) if c.field in ("addressLocality", "postalCode") and m.result == SAME}
    loose: dict[tuple[str, str], list[str]] = {}
    for claim, match in zip(claims, matches):
        if match.result != SAME and whole.find(claim).result == SAME:
            match = Match(HAND, "only in a hidden part of the page",
                          "The page has it, but in a part marked as hidden. That's fine if a click opens it, and a problem if nobody ever sees it.")
        elif match.result == MISSING and side.find(claim).result == SAME:
            match = Match(HAND, "only in a link or picture description",
                          "The page has it behind a link or as a picture's description, but not in words. Write it out to be safe.")
        elif match.result == MISSING and claim.field == "addressRegion" and claim.entity in located:
            match = Match(HAND, "city or postal code only", "The page shows the city or postal code, but not the state or region.")
        elif match.result == MISSING and others.get(claim.kind):
            found = others[claim.kind]
            if len(found) == 1 and lost[claim.kind] == 1:
                match = Match(DIFFERENT, found[0])
            else:
                match.shown = "not found; the page shows " + ", ".join(found[:3])
        if match.result == MISSING and not claim.firm:
            loose.setdefault((claim.entity, claim.field), []).append(claim.value)
            continue
        plain = PLAIN_NAMES.get(claim.field, claim.field)
        name = plain if claim.entity == owner else f"{plain} ({claim.entity})"
        value = f"{claim.value} {claim.currency}".strip()
        if match.bare_number and others["price"]:
            match.note += f" It also shows {', '.join(others['price'][:3])}."
        check.facts.append(Fact(name, value, match.shown or "not found", match.result))
        term = plain if plain == claim.field else f"{plain} ({claim.field})"
        said = f'The labels say the {term} of {claim.entity} is "{value}"'
        if match.result == DIFFERENT:
            check.error(f'{said}, but the page shows "{match.shown}" and not that value.')
        elif match.result == MISSING:
            check.error(f"{said}, but the page's visible text doesn't show it.")
        elif match.result == HAND:
            check.by_hand(f"{said}. {match.note}")
    for (entity, field), missed in loose.items():
        plain = PLAIN_NAMES[field]
        listed = ", ".join(missed[:3]) + (f" and {len(missed) - 3} more" if len(missed) > 3 else "")
        check.facts.append(Fact(plain if entity == owner else f"{plain} ({entity})", listed, "not found word for word", HAND))
        check.by_hand(f"The labels give this {plain} ({field}) for {entity}: {listed}. The page may say it in other words.")
    left_out = _not_compared(ctx)
    if left_out:
        check.info("In the labels, but not compared with the page: " + ", ".join(left_out) + ".")
    check.summary = f"{len(claims)} facts compared with the visible text." if claims else "No facts to compare."
    return check


# --- what the labels say ---

def facts(ctx: Context):
    """Yield a Claim for each fact machines would take from the labels."""
    for node in ctx.identity_nodes():
        entity = _name(node) or "the " + "/".join(types_of(node))
        for field in IDENTITY_FIELDS:
            for value in text_values(node, field):
                yield _claim(entity, field, value)
        for place in map(ctx.full, values(node, "address") + values(node, "contactPoint")):
            if isinstance(place, dict):
                for field in ADDRESS_FIELDS + ("telephone", "email"):
                    for value in text_values(place, field):
                        yield _claim(entity, field, value)
        for field in ("parentOrganization", "founder", "jobTitle", "areaServed"):
            for value in _names(ctx, node, field):
                if len(value) > 3:  # a code such as "US" can't be looked for in text
                    yield _claim(entity, field, value, firm=False)
        for field in ("hasOfferCatalog", "makesOffer"):
            for value in _offered(ctx, values(node, field)):
                yield _claim(entity, field, value, firm=False)
        for field in ("identifier", "hasCredential") + ID_FIELDS:
            for value in _numbers(values(node, field)):
                yield _claim(entity, field, value, firm=False)
    main = ctx.main_identity()
    for node in ctx.parsed.nodes:
        if _name(node) and any(ctx.vocab.is_a(t, base) for t in types_of(node) for base in ("Service", "Product")):
            yield _claim((_name(main) if main else "") or _name(node), "Service or Product name", _name(node), firm=False)
        yield from _prices(node, _name(node), "")


def _claim(entity: str, field: str, value: str, firm: bool = True, currency: str = "") -> Claim:
    kind = {"telephone": "phone", "email": "email", "foundingDate": "year", "addressRegion": "region", "streetAddress": "street",
            "postalCode": "code", "addressLocality": "place", "name": "name", "legalName": "name", "alternateName": "name",
            "parentOrganization": "name", "areaServed": "place"}.get(field, "price" if field in PRICE_FIELDS else "text")
    # Site builders often leave "&amp;" inside JSON-LD, where nothing turns it back into "&".
    return Claim(entity, field, " ".join(html.unescape(value).split()), kind, firm, currency)


def _name(node: dict) -> str:
    return " ".join(html.unescape((text_values(node, "name") or [""])[0]).split())


def _names(ctx: Context, node: dict, prop: str) -> list[str]:
    return text_values(node, prop) + [n for v in map(ctx.full, values(node, prop)) if isinstance(v, dict) for n in text_values(v, "name")]


def _offered(ctx: Context, items: list) -> list[str]:
    """Names of the services or products in a catalog, at any depth. The catalog's own name isn't a fact."""
    out = []
    for item in items:
        if isinstance(item, dict):
            for thing in map(ctx.full, values(item, "itemOffered")):
                if isinstance(thing, dict):
                    out += text_values(thing, "name")
            out += _offered(ctx, values(item, "itemListElement")) + _offered(ctx, values(item, "hasOfferCatalog"))
    return out


def _numbers(items: list) -> list[str]:
    out = []
    for item in items:
        if isinstance(item, dict):
            out += text_values(item, "value") or _numbers(values(item, "identifier"))
        elif isinstance(item, (str, int)) and "://" not in str(item):
            out.append(str(item))
    return [v for v in out if any(ch.isdigit() for ch in v)]


def _prices(value, entity: str, currency: str):
    if isinstance(value, list):
        for item in value:
            yield from _prices(item, entity, currency)
    elif isinstance(value, dict):
        offered = [v for v in values(value, "itemOffered") if isinstance(v, dict)]
        entity = _name(value) or next(filter(None, map(_name, offered)), "") or entity
        currency = (text_values(value, "priceCurrency") or [currency])[0]
        for field in PRICE_FIELDS:
            for amount in text_values(value, field):
                yield _claim(entity or "this page's offer", field, amount, currency=currency.upper())
        for key, item in value.items():
            if not key.startswith("@"):
                yield from _prices(item, entity, currency)


COMPARED = {*IDENTITY_FIELDS, *ADDRESS_FIELDS, *PRICE_FIELDS, *ID_FIELDS, "address", "contactPoint", "parentOrganization", "founder",
            "jobTitle", "areaServed", "hasOfferCatalog", "makesOffer", "identifier", "hasCredential", "offers", "priceCurrency",
            "priceSpecification", "url", "sameAs", "disambiguatingDescription", "additionalType", "leiCode", "mainEntityOfPage",
            "publisher", "isPartOf", "about", "logo", "image"}


def _not_compared(ctx: Context) -> list[str]:
    return sorted({short(key) for node in ctx.parsed.nodes for key in node if not key.startswith("@")} - COMPARED)


# --- what the page says ---

class PageText:
    def __init__(self, text: str) -> None:
        self.raw = re.sub(r"[ \t\r\n]+", " ", text)  # not other spaces: "1\u00a0200" is one number
        self._indexes: dict[str, tuple] = {}

    def find(self, claim: Claim) -> Match:
        if not claim.value:
            return Match(SAME, "(empty)")
        special = {"phone": self._phone, "email": self._email, "year": self._year, "region": self._region,
                   "street": self._street, "code": self._code, "name": self._company}.get(claim.kind)
        if claim.kind == "price":
            return self._price(claim)
        return special(claim.value) if special else self._words(claim.value, claim.kind)

    def contains(self, value: str) -> bool:
        return self._words(value, "text").result == SAME

    def words_before(self, value: str) -> int:
        joined, starts, _ = self._index("text")
        at = joined.find("".join(w for w, _, _ in _tokens(value, {})))
        return len(self.raw[:starts.get(at, 0)].split())

    def unclaimed(self, kind: str, claims: list[Claim]) -> list[str]:
        """Phone numbers, emails or prices on the page that no label mentions."""
        if kind == "price":
            wanted = {a for c in claims for a in _amounts(c.value)}
            found = [m.group().strip() for m, amounts, _ in self._prices_shown if not amounts & wanted]
        elif kind == "phone":
            wanted = {n for c in claims for n in _national(c.value)}
            found = [m.group().strip() for m in US_PHONE.finditer(self.raw)
                     if not re.match(r"\d{4}-\d\d-\d\d", m.group()) and not any(_digits(m.group()).endswith(n) for n in wanted)]
        else:
            wanted = {c.value.casefold() for c in claims}
            found = [m.group() for m in EMAIL.finditer(self.raw) if m.group().casefold().rstrip(".") not in wanted]
        return list(dict.fromkeys(found))

    # Words are compared without spaces or punctuation, but a match must start and end where a word does.
    # So "O'Brien" matches "OBrien" and "J.D." matches "JD", but "Acme" doesn't match "Acmeville".
    def _index(self, kind: str):
        words = WORD_MAPS.get(kind, {})
        key = kind if words else "text"
        if key not in self._indexes:
            joined, starts, ends = [], {}, {}
            at = 0
            for word, start, end in _tokens(self.raw, words):
                starts[at] = start
                joined.append(word)
                at += len(word)
                ends[at] = end
            self._indexes[key] = ("".join(joined), starts, ends)
        return self._indexes[key]

    def _seek(self, needle: str, kind: str) -> str:
        joined, starts, ends = self._index(kind)
        at = joined.find(needle) if needle else -1
        while at >= 0:
            if at in starts and at + len(needle) in ends:
                return self.raw[starts[at]:ends[at + len(needle)]]
            at = joined.find(needle, at + 1)
        return ""

    def _words(self, value: str, kind: str) -> Match:
        if NO_SPACES.search(value):
            squeezed = [re.sub(r"\s", "", unicodedata.normalize("NFKC", t)).casefold() for t in (value, self.raw)]
            return Match(SAME, value) if squeezed[0] in squeezed[1] else Match(MISSING)
        needle = "".join(w for w, _, _ in _tokens(value, WORD_MAPS.get(kind, {})))
        if not needle:  # a value that is only symbols
            return Match(HAND, note="The tool can't search for this value.")
        shown = self._seek(needle, kind)
        return Match(SAME, shown) if shown else Match(MISSING)

    def _company(self, value: str) -> Match:
        match = self._words(value, "name")
        if match.result != MISSING:
            return match
        words = [w for w, _, _ in _tokens(value, COMPANY_WORDS)]
        joined = "".join(words)
        for ending in ("llc", "ltdliabilityco"):  # "LLC" written out, or the other way round
            other = "ltdliabilityco" if ending == "llc" else "llc"
            if joined.endswith(ending):
                shown = self._seek(joined.removesuffix(ending) + other, "name")
                if shown:
                    return Match(SAME, shown)
                words = [joined.removesuffix(ending), ending]
        if words[0] == "the" and self._seek("".join(words[1:]), "name"):
            return Match(HAND, self._seek("".join(words[1:]), "name"), "The page shows the name without \"The\".")
        if len(words) > 1 and (words[-1] in COMPANY_ENDINGS or words[-1] == "ltdliabilityco"):
            shown = self._seek("".join(words[:-1]), "name")
            if shown:
                return Match(HAND, shown, "The page shows the name without that ending.")
        return match

    def _phone(self, value: str) -> Match:
        for number in _national(value):
            digits = SEP.join(number)
            pattern = rf"(?<!\d)(?:\+?\d{{1,3}}{SEP})?\(?0?\)?{SEP}{digits}(?!\d)"
            found = re.search(pattern, self.raw)
            if found:
                return Match(SAME, found.group().strip(" -./"))
            for lettered in re.finditer(r"(?<!\w)(?:1[\s.\-])?\(?\d{3}\)?[\s.\-]+(?=[A-Z0-9\-]*[A-Z])[A-Z0-9][A-Z0-9\-]{5,}", self.raw):
                if _digits(lettered.group().translate(KEYPAD)).removeprefix("1").startswith(number):
                    return Match(SAME, lettered.group().strip())
            if len(number) == 10:
                local = re.search(rf"(?<!\d)(?<!\d[\s.\-)])(?<!\)\s){SEP.join(number[-7:])}(?!\d)", self.raw)
                if local:
                    return Match(HAND, local.group().strip(), "The page shows a number that ends the same way, without the area code.")
        if not _national(value):
            return Match(HAND, note="The tool can't read this as a phone number.")
        return Match(MISSING)

    def _email(self, value: str) -> Match:
        wanted = value.casefold().removeprefix("mailto:")
        text = re.sub(r"\s*[\[(]\s*at\s*[\])]\s*", "@", self.raw.casefold())
        text = re.sub(r"\s*[\[(]\s*dot\s*[\])]\s*", ".", text)
        text = re.sub(r"\s*@\s*", "@", text)
        if re.search(rf"(?<![\w.+\-]){re.escape(wanted)}(?![\w\-])", text):
            return Match(SAME, wanted)
        if re.search(r"\[email\W?protected\]", text):
            return Match(HAND, "[email protected]", "The site hides email addresses with a script (a Cloudflare setting). "
                         "People see the address, but AI crawlers see \"[email protected]\".")
        return Match(MISSING)

    def _year(self, value: str) -> Match:
        found = re.search(r"(?<!\d)(?:1[5-9]|20)\d\d(?!\d)", value)
        if not found:
            return Match(HAND, note="The tool can't find a year in this date.")
        year = found.group()
        said = {m.group(1): m.group() for m in FOUNDED.finditer(self.raw)}
        if year in said:
            return Match(SAME, said[year])
        on_page = re.search(rf"(?<!\d){year}(?!\d)", self.raw)
        if said and on_page:
            return Match(HAND, next(iter(said.values())), f"The page also shows {year}, but not as the founding year.")
        if said:
            return Match(DIFFERENT, next(iter(said.values())))
        if on_page:
            return Match(SAME, year)
        near = re.search(rf"['\u2019]{year[2:]}\b|\b\d{{2,3}}\+?\s+years\b", self.raw)
        return Match(HAND, near.group(), "This may be the same fact, written another way.") if near else Match(MISSING)

    def _region(self, value: str) -> Match:
        plain = value.casefold()
        full = US_STATES.get(plain, plain)
        codes = {abbr.upper() for abbr, name in US_STATES.items() if name == full}
        if len(value) <= 3:
            codes.add(value.upper())  # upper case only, because "or", "in" and "me" are also words
        else:
            match = self._words(value, "text")
            if match.result == SAME:
                return match
        for code in codes:
            if re.search(rf"\b{re.escape(code)}\b", self.raw):
                return Match(SAME, code)
        return self._words(full, "text") if len(full) > 3 else Match(MISSING)

    def _street(self, value: str) -> Match:
        match = self._words(value, "street")
        words = [w for w, _, _ in _tokens(value, STREET_WORDS)]
        if match.result != MISSING or len(words) < 2 or not words[0][:1].isdigit():
            return match
        generic = set(STREET_WORDS.values())
        core = next((w for w in words[1:] if w not in generic or w[:1].isdigit()), "")
        page = list(_tokens(self.raw, STREET_WORDS))
        other = ""
        for i, (word, _, end) in enumerate(page):
            if word != core:
                continue
            for before in (i - 1, i - 2):
                if before >= 0 and page[before][0][:1].isdigit():
                    last = page[i + 1][2] if i + 1 < len(page) and page[i + 1][0] in generic else end
                    shown = self.raw[page[before][1]:last]
                    if page[before][0] == words[0]:
                        return Match(HAND, shown, "The page shows an address that looks the same but isn't written the same.")
                    other = other or shown
        return Match(HAND, other, "The page shows another number on the same street.") if other else match

    def _code(self, value: str) -> Match:
        return self._words(re.sub(r"^(\d{5})-\d{4}$", r"\1", value), "text")

    @cached_property
    def _prices_shown(self) -> list:
        return list(self._money())

    @cached_property
    def _numbers_shown(self) -> dict[Decimal, str]:
        return {amount: m.group() for m in re.finditer(AMOUNT, self.raw) for amount in _amounts(m.group())}

    def _money(self):
        """Every price on the page: (match, amounts it could mean, currency codes it could mean)."""
        for m in PRICE.finditer(self.raw):
            first = m["a"] or m["c"]
            amounts = _amounts(first)
            if m["cents"] and "." not in first:
                amounts |= {a + Decimal(m["cents"]) / 100 for a in amounts}  # "$29" with small raised "99"
            size = (m["size"] or "").strip().lower()
            if size:
                amounts = {a * (1_000_000 if size == "million" else 1000) for a in amounts}
            if m["b"]:
                amounts |= _amounts(m["b"])
            sign = (m["before"] or m["after"]).lower()
            yield m, amounts, MONEY_CODES.get(sign) or (DOLLARS if sign in ("$", "dollars") else {sign.upper()})

    def _price(self, claim: Claim) -> Match:
        wanted = _amounts(claim.value)
        if not wanted:
            return Match(HAND, note="The tool can't read this as a price.")
        same = [(m, codes) for m, amounts, codes in self._prices_shown if amounts & wanted]
        for m, codes in same:
            if not claim.currency or claim.currency in codes:
                return Match(SAME, m.group().strip())
        if same:
            return Match(HAND, same[0][0].group().strip(), f"The number is the same, but the labels give the currency as {claim.currency}.")
        if wanted == {Decimal(0)} and re.search(r"\bfree\b", self.raw, re.I):
            return Match(HAND, "free", "The page uses the word \"free\", which may be about this price.")
        bare = next((self._numbers_shown[a] for a in wanted if a in self._numbers_shown), "")
        if bare:
            return Match(HAND, bare, "The page shows this number, but not next to a currency sign.", bare_number=True)
        return Match(MISSING)


def _tokens(text: str, words: dict[str, str]):
    """(word, start, end) for each word, in one spelling. "&" counts as "and"."""
    for m in re.finditer(r"[^\W_]+|&", text):
        word = unicodedata.normalize("NFKD", m.group())
        word = "".join(ch for ch in same_marks(word) if not unicodedata.combining(ch))
        word = "and" if word == "&" else word
        yield words.get(word, word), m.start(), m.end()


def _national(value: str) -> list[str]:
    """The digits of a phone number without its country code, extension or leading zero."""
    value = re.split(r"(?i)\s*(?:ext\.?|extension|x|#|;ext=)\s*\d+\s*$", value.removeprefix("tel:"))[0]
    value = re.sub(r"^[^\d+(]+", "", value)
    if len(_digits(value)) < 10:  # letters stand for digits only when there are too few digits
        value = value.upper().translate(KEYPAD)
    digits = _digits(value)
    if value.strip().startswith(("+", "00")):
        digits = digits.removeprefix("00")
        digits = digits[1 if digits.startswith(ONE_DIGIT_CODES) else 2 if digits[:2] in TWO_DIGIT_CODES else 3:]
    elif len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    digits = digits.lstrip("0")
    return [digits] if len(digits) >= 7 else []


def _amounts(text: str) -> set[Decimal]:
    """Every amount this could mean. "1.200" is 1200 in Germany and 1.2 elsewhere, so both count."""
    found = re.search(AMOUNT, text)
    if not found:
        return set()
    number = re.sub(r"['\u2019\u00a0\u202f]", "", found.group())
    mark = max(number.rfind("."), number.rfind(","))
    if mark < 0:
        return {Decimal(number)}
    whole, rest = re.sub(r"[.,]", "", number[:mark]), number[mark + 1:]
    if len(rest) != 3:
        return {Decimal(f"{whole}.{rest}")}
    out = {Decimal(whole + rest)}
    if number[mark] == "." and number.count(".") == 1 and "," not in number:
        out.add(Decimal(f"{whole}.{rest}"))
    return out


def _digits(text: str) -> str:
    return "".join(ch for ch in text if ch.isdigit())


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold().replace("&", " and ")
    text = re.sub(r"[^\w\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()
