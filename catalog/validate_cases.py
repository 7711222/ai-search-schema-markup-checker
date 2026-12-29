#!/usr/bin/env python3
"""Check the hard-case library and the page-type defaults.

Usage (from the repo root):
    python3 catalog/validate_cases.py

Checks:
  1. catalog/cases.yaml parses and matches catalog/cases.schema.json.
  2. There are exactly 9 cases, numbered 1 to 9, with no repeated id.
  3. Every schema.org type and property a case names exists in
     catalog/schemaorg-terms.json, and each property is used on its type or on
     one of that type's parent types.
  4. Every type named in catalog/page-types.yaml exists.
Prints "Cases OK: 9 cases, 51 property uses checked" and
"Page types OK: 9 page types, 17 schema.org types checked" when all pass.
Exit code 1 on any failure.
"""
import json
import sys
from pathlib import Path

import yaml

try:
    import jsonschema
except ImportError:  # pragma: no cover
    jsonschema = None

HERE = Path(__file__).resolve().parent


def load_yaml(path):
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def ancestors(types, name):
    seen, stack = set(), list(types.get(name, []))
    while stack:
        p = stack.pop()
        if p not in seen:
            seen.add(p)
            stack.extend(types.get(p, []))
    return seen


def main():
    errors = []
    vocab = json.loads((HERE / "schemaorg-terms.json").read_text(encoding="utf-8"))
    types, props = vocab["types"], vocab["properties"]
    cases_doc = load_yaml(HERE / "cases.yaml")

    schema_path = HERE / "cases.schema.json"
    if jsonschema is not None and schema_path.exists():
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        for e in jsonschema.Draft202012Validator(schema).iter_errors(cases_doc):
            errors.append("schema: " + "/".join(str(x) for x in e.path) + ": " + e.message)

    cases = cases_doc.get("cases", []) if isinstance(cases_doc, dict) else []
    if len(cases) != 9:
        errors.append(f"expected 9 cases, found {len(cases)}")
    ids = [c.get("id") for c in cases]
    if len(set(ids)) != len(ids):
        errors.append("a case id repeats")
    if sorted(c.get("number") for c in cases) != list(range(1, 10)):
        errors.append("case numbers must be 1 to 9")

    allowed = {"not tested", "partly", "no change found", "change found"}
    uses = 0
    for c in cases:
        status = (c.get("tested") or {}).get("status")
        if status not in allowed:
            errors.append(f"{c.get('id')}: tested status '{status}' is not allowed")
        for u in c.get("uses", []):
            t = u.get("type")
            if t not in types:
                errors.append(f"{c.get('id')}: unknown type '{t}'")
                continue
            for p in u.get("properties", []):
                uses += 1
                if p not in props:
                    errors.append(f"{c.get('id')}: unknown property '{p}'")
                    continue
                domain = set(props[p].get("domain", []))
                if t not in domain and not (ancestors(types, t) & domain):
                    errors.append(f"{c.get('id')}: property '{p}' is not used on '{t}' or a parent type")

    pt = load_yaml(HERE / "page-types.yaml")
    page_types = pt.get("page_types", []) if isinstance(pt, dict) else []
    pt_uses = 0
    for row in page_types:
        for t in row.get("use", []):
            pt_uses += 1
            if t not in types:
                errors.append(f"page type {row.get('page_type')}: unknown type '{t}'")

    if errors:
        for e in errors:
            print("ERROR:", e)
        print(f"Cases check FAILED: {len(errors)} problem(s)")
        return 1
    print(f"Cases OK: {len(cases)} cases, {uses} property uses checked")
    print(f"Page types OK: {len(page_types)} page types, {pt_uses} schema.org types checked")
    return 0


if __name__ == "__main__":
    sys.exit(main())
