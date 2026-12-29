#!/usr/bin/env python3
"""Validate catalog/layers.yaml against catalog/schema.json. Usage: python3 validate_catalog.py"""
import json, sys, pathlib
import yaml
from jsonschema import Draft202012Validator

here = pathlib.Path(__file__).parent
data = yaml.safe_load((here / "layers.yaml").read_text())
schema = json.loads((here / "schema.json").read_text())
errors = sorted(Draft202012Validator(schema).iter_errors(data), key=lambda e: list(e.path))
layers = data.get("layers", [])
ids = [l.get("id") for l in layers]
nums = [l.get("number") for l in layers]
if len(set(ids)) != len(ids):
    errors.append("duplicate layer id")
if nums != list(range(1, 16)):
    errors.append(f"layer numbers are not 1..15 in order: {nums}")
if errors:
    for e in errors:
        print("ERROR:", getattr(e, "message", e), list(getattr(e, "path", [])))
    sys.exit(1)
print(f"Catalog OK: {len(layers)} layers")
for l in layers:
    print(f"  {l['number']:>2} {l['id']:<32} cited: {l['cited']['status']:<14} tested: {l['tested']['status']}")
