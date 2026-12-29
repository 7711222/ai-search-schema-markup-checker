"""The fact file: the one place a company's facts are written down."""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .context import site_key
from .safety import SafeLoader, unsafe_fact
from .vocab import Vocab

QID = re.compile(r"^Q\d+$")


class FactError(ValueError):
    """The fact file has problems. `problems` lists each one in plain words."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("\n".join(problems))
        self.problems = problems


@dataclass
class Address:
    street: str = ""
    city: str = ""
    region: str = ""
    postal_code: str = ""
    country: str = ""

    def lines(self) -> str:
        tail = " ".join(p for p in (self.region, self.postal_code) if p)
        return ", ".join(p for p in (self.street, self.city, tail, self.country) if p)


@dataclass
class Confusion:
    name: str
    difference: str


@dataclass
class Location:
    name: str
    type: str = "Organization"
    address: Address | None = None
    telephone: str = ""
    email: str = ""
    url: str = ""


@dataclass
class Offering:
    name: str
    description: str = ""
    concept: str = ""  # Wikidata QID for what this is, e.g. Q1156145
    includes: list["Offering"] = field(default_factory=list)


@dataclass
class Facts:
    name: str
    url: str
    description: str
    type: str = "Organization"
    legal_name: str = ""
    alternate_names: list[str] = field(default_factory=list)
    founded: str = ""
    telephone: str = ""
    email: str = ""
    logo: str = ""
    address: Address | None = None
    concepts: list[str] = field(default_factory=list)  # QIDs for what the company is
    not_to_be_confused_with: list[Confusion] = field(default_factory=list)
    profiles: list[str] = field(default_factory=list)
    wikidata: str = ""
    lei: str = ""
    parent: dict | None = None
    locations: list[Location] = field(default_factory=list)
    offerings: list[Offering] = field(default_factory=list)
    claims: list[str] = field(default_factory=list)
    questions: list[str] = field(default_factory=list)  # extra questions for `proof test`

    @property
    def id(self) -> str:
        return self.url.rstrip("/") + "/#organization"


def load(path: str | Path, vocab: Vocab | None = None) -> Facts:
    with open(path, encoding="utf-8") as handle:
        data = yaml.load(handle, Loader=SafeLoader) or {}
    return parse(data, vocab)


def parse(data: dict, vocab: Vocab | None = None) -> Facts:
    problems: list[str] = []
    company = data.get("company") or {}
    if not isinstance(company, dict):
        raise FactError(["`company` must be a section with the company's facts."])

    def text(section: dict, key: str, where: str, required: bool = False) -> str:
        value = section.get(key)
        if value is None or value == "":
            if required:
                problems.append(f"{where}: `{key}` is required.")
            return ""
        if isinstance(value, (dict, list)):
            problems.append(f"{where}: `{key}` must be plain text.")
            return ""
        return str(value).strip()

    def texts(section: dict, key: str, where: str) -> list[str]:
        value = section.get(key) or []
        if isinstance(value, (str, int)):
            value = [value]
        if not isinstance(value, list):
            problems.append(f"{where}: `{key}` must be a list.")
            return []
        return [str(v).strip() for v in value if str(v).strip()]

    def address(value, where: str) -> Address | None:
        if not value:
            return None
        if not isinstance(value, dict):
            problems.append(f"{where}: `address` must have street, city, region, postal_code and country.")
            return None
        return Address(**{k: text(value, k, where) for k in ("street", "city", "region", "postal_code", "country")})

    def qid(value: str, where: str) -> str:
        if value and not QID.match(value):
            problems.append(f'{where}: "{value}" isn\'t a Wikidata ID. Use the Q number, such as Q4830453.')
            return ""
        return value

    def org_type(value: str, where: str) -> str:
        value = value or "Organization"
        if vocab is not None:
            if not vocab.is_class(value):
                problems.append(f'{where}: "{value}" isn\'t a schema.org {vocab.version} type.')
            elif not vocab.is_a(value, "Organization"):
                problems.append(f'{where}: "{value}" isn\'t a kind of Organization.')
        return value

    url = text(company, "url", "company", required=True)
    if url and not url.lower().startswith(("http://", "https://")):
        problems.append("company: `url` must be a full address starting with https://")

    def full_url(value: str, where: str) -> str:
        if value and not value.lower().startswith(("http://", "https://")):
            problems.append(f'{where}: "{value}" must be a full address starting with https://')
            return ""
        return value

    profiles = []
    for link in texts(company, "profiles", "company"):
        link = full_url(link, "company.profiles")
        if link and url and site_key(link) == site_key(url):
            problems.append(f"company.profiles: {link} is on the company's own site. Profiles are the company's pages elsewhere.")
        elif link:
            profiles.append(link)
    if "wikidata.org" in " ".join(profiles):
        problems.append("company.profiles: put the company's Wikidata item under identifiers.wikidata, not profiles.")

    confusions = []
    for i, item in enumerate(company.get("not_to_be_confused_with") or []):
        where = f"company.not_to_be_confused_with[{i + 1}]"
        if not isinstance(item, dict):
            problems.append(f"{where}: give `name` and `difference`.")
            continue
        confusions.append(Confusion(text(item, "name", where, True), text(item, "difference", where, True)))

    identifiers = company.get("identifiers") or {}
    parent = company.get("parent_organization")
    if parent is not None and not (isinstance(parent, dict) and parent.get("name")):
        problems.append("company.parent_organization: give at least `name`.")
        parent = None

    locations = []
    for i, item in enumerate(data.get("locations") or []):
        where = f"locations[{i + 1}]"
        if not isinstance(item, dict):
            problems.append(f"{where}: must be a section with name and address.")
            continue
        locations.append(Location(
            name=text(item, "name", where, True),
            type=org_type(text(item, "type", where), where),
            address=address(item.get("address"), where),
            telephone=text(item, "telephone", where),
            email=text(item, "email", where),
            url=full_url(text(item, "url", where), where),
        ))

    def offering(item, where: str) -> Offering | None:
        if isinstance(item, str):
            return Offering(name=item.strip())
        if not isinstance(item, dict):
            problems.append(f"{where}: must be a name or a section with name.")
            return None
        children = [offering(child, f"{where}.includes[{j + 1}]") for j, child in enumerate(item.get("includes") or [])]
        return Offering(
            name=text(item, "name", where, True),
            description=text(item, "description", where),
            concept=qid(text(item, "concept", where), where),
            includes=[c for c in children if c],
        )

    offerings = [o for o in (offering(item, f"offerings[{i + 1}]") for i, item in enumerate(data.get("offerings") or [])) if o]

    facts = Facts(
        name=text(company, "name", "company", required=True),
        url=url,
        description=text(company, "description", "company", required=True),
        type=org_type(text(company, "type", "company"), "company"),
        legal_name=text(company, "legal_name", "company"),
        alternate_names=texts(company, "alternate_names", "company"),
        founded=text(company, "founded", "company"),
        telephone=text(company, "telephone", "company"),
        email=text(company, "email", "company"),
        logo=full_url(text(company, "logo", "company"), "company.logo"),
        address=address(company.get("address"), "company"),
        concepts=[qid(q, "company.concepts") for q in texts(company, "concepts", "company")],
        not_to_be_confused_with=confusions,
        profiles=profiles,
        wikidata=qid(text(identifiers, "wikidata", "company.identifiers"), "company.identifiers"),
        lei=text(identifiers, "lei", "company.identifiers").upper(),
        parent=parent,
        locations=locations,
        offerings=offerings,
        claims=texts(data, "claims", "claims"),
        questions=texts(data, "questions", "questions"),
    )
    if facts.lei:
        from .identified import lei_checksum_ok
        if not lei_checksum_ok(facts.lei):
            problems.append(f'company.identifiers: the LEI "{facts.lei}" isn\'t valid (wrong length or check digits).')
    if facts.founded and not re.match(r"^\d{4}(-\d{2}(-\d{2})?)?$", facts.founded):
        problems.append(f'company: `founded` must be a year or a date such as 1987 or 1987-05-01, not "{facts.founded}".')
    if problems:
        raise FactError(problems)
    return facts


# The site-plan fact file (examples/facts.example.yaml). The older `company:` format above is unchanged.

PLAN_GROUPS = ("locations", "people", "services", "products", "articles")
# The field names the tool knows. `unsure` may name one of these, or any other field written in that section.
PLAN_FIELDS = ("name", "home_url", "type", "description", "legal_name", "alternate_names", "not_to_be_confused_with",
               "same_as", "street", "city", "region", "postal_code", "country", "telephone", "email", "role", "works_for")
FOUNDER = {"founder": "the founder", "co-founder": "a co-founder", "cofounder": "a cofounder"}


@dataclass
class PlanEntity:
    kind: str  # organization, location, person, service, product, article
    id: str
    name: str
    home_url: str
    source: str
    status: str
    unsure: list[str]
    fields: dict

    @property
    def publishable(self) -> bool:
        """The owner confirmed this entity, and its name."""
        return self.status == "confirmed" and "name" not in self.unsure

    def shown(self, field: str):
        """A field's value, or None when it is empty or the owner has not confirmed it."""
        if self.status != "confirmed" or field in self.unsure:
            return None
        value = self.fields.get(field)
        return value if value not in (None, "", []) else None

    @property
    def founder(self) -> bool:
        """The confirmed role says founder. "Assistant to the founder" does not."""
        parts = re.split(r"\s*(?:,|&|/|\band\b)\s*", str(self.shown("role") or "").strip().casefold())
        return self.kind == "person" and any(part in FOUNDER for part in parts)

    def works_for(self, org: "PlanEntity") -> bool:
        return self.shown("works_for") in (org.id, org.name)


@dataclass
class PlanFacts:
    site: str
    entities: list[PlanEntity]

    def of(self, kind: str) -> list[PlanEntity]:
        return [e for e in self.entities if e.kind == kind]


class _AsWritten(SafeLoader):
    """Keeps numbers as the owner typed them. YAML reads an unquoted ZIP code 02134 as the number 1116."""


for _tag in ("int", "float"):
    _AsWritten.add_constructor(f"tag:yaml.org,2002:{_tag}", lambda loader, node: node.value)


def load_plan(path: str | Path) -> PlanFacts:
    try:
        data = yaml.load(Path(path).read_text(encoding="utf-8"), Loader=_AsWritten) or {}
    except OSError as exc:
        raise FactError([f"Couldn't read {path}: {exc.strerror}."]) from exc
    except yaml.YAMLError as exc:
        raise FactError([f"{path} isn't readable YAML: {exc}"]) from exc
    return parse_plan(data)


def parse_plan(data: dict) -> PlanFacts:
    if not isinstance(data, dict):
        raise FactError(["The fact file must be a set of named sections."])
    problems = [problem for problem in (unsafe_fact([key, value]) for key, value in data.items()) if problem]
    site = str(data.get("site") or "").strip()
    if not site.lower().startswith(("http://", "https://")):
        problems.append("`site` must be the website's address, starting with https://.")
    entities: list[PlanEntity] = []
    org = data.get("organization")
    if not isinstance(org, dict):
        problems.append("The fact file needs an `organization` section.")
    else:
        entities.append(_plan_entity("organization", org, "organization", site, problems))
    kinds = {"locations": "location", "people": "person", "services": "service", "products": "product", "articles": "article"}
    for group, kind in kinds.items():
        rows = data.get(group) or []
        if not isinstance(rows, list):
            problems.append(f"`{group}` must be a list.")
            continue
        for i, row in enumerate(rows, start=1):
            if not isinstance(row, dict):
                problems.append(f"{group}[{i}] must be a section of facts.")
                continue
            entities.append(_plan_entity(kind, row, f"{group}[{i}]", site, problems))
    ids = [e.id for e in entities if e.id]
    for ident in dict.fromkeys(ids):
        if ids.count(ident) > 1:
            problems.append(f'Two entities share the @id "{ident}". Each thing needs its own.')
    homes = [e.home_url for e in entities if e.home_url]
    for home in dict.fromkeys(homes):
        if homes.count(home) > 1:
            problems.append(f'Two entities share the home URL "{home}".')
    if problems:
        raise FactError(problems)
    return PlanFacts(site, entities)


def _plan_entity(kind: str, row: dict, where: str, site: str, problems: list[str]) -> PlanEntity:
    name = str(row.get("name") or "").strip()
    if not name:
        problems.append(f"{where}: `name` is required.")
    source = str(row.get("source") or "").strip()
    status = str(row.get("status") or "").strip()
    if not source:
        problems.append(f"{where}: `source` is missing. Write `owner`, or a page on the owner's own site.")
    elif source != "owner" and not source.lower().startswith(("http://", "https://")):
        problems.append(f'{where}: `source` must be `owner` or a full address, not "{source}".')
    elif source != "owner" and site and not _same_site(source, site):
        problems.append(f'{where}: `source` "{source}" is not on the owner\'s own site.')
    if status not in ("confirmed", "unsure"):
        problems.append(f"{where}: `status` is missing or isn't `confirmed` or `unsure`.")
    unsure = row.get("unsure") or []
    if isinstance(unsure, str):
        unsure = [unsure]
    if not isinstance(unsure, list):
        problems.append(f"{where}: `unsure` must be a list of field names.")
        unsure = []
    fields = list(dict.fromkeys([*(str(key) for key in row), *PLAN_FIELDS]))
    for item in unsure:
        if str(item) not in fields:  # a misspelled name would publish the fact the owner wanted held back
            close = difflib.get_close_matches(str(item), fields, n=1)
            hint = f" Did you mean `{close[0]}`?" if close else ""
            problems.append(f"{where}: `unsure` lists `{item}`, which isn't a field in this section.{hint}")
    home = str(row.get("home_url") or "").strip()
    ident = str(row.get("id") or "").strip()
    if not ident and home and site:
        ident = site.rstrip("/") + (home if home.startswith("/") else "/" + home)
        if not ident.endswith("/"):
            ident += "/"
        ident = ident.rstrip("/") + "/#" + kind
    if not ident:
        problems.append(f"{where}: give an `id`, or a `home_url` so one can be made.")
    return PlanEntity(kind, ident, name, home, source, status, [str(u) for u in unsure], row)


def _same_site(url: str, site: str) -> bool:
    def host(value: str) -> str:
        rest = value.split("://", 1)[-1]
        name = rest.split("/", 1)[0].lower()
        return name[4:] if name.startswith("www.") else name
    return host(url) == host(site)
