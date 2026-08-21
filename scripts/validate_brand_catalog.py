#!/usr/bin/env python3
from __future__ import annotations

import json
from pathlib import Path

from jsonschema import Draft202012Validator

from select_expressions import ROOT, load


def validate_all():
    errors = []
    catalog_path = ROOT / "catalog" / "brand-pack-catalog.json"
    catalog = load(catalog_path)
    catalog_schema = load(ROOT / "schemas" / "brand-pack-catalog.schema.json")
    brand_schema = load(ROOT / "schemas" / "brand-pack.schema.json")
    for error in Draft202012Validator(catalog_schema).iter_errors(catalog):
        errors.append("catalog schema: " + error.message)

    ids = set()
    active_aliases = {}
    stats = {"entries": 0, "active": 0, "validated_fixture": 0, "curated": 0}
    for entry in catalog.get("entries", []):
        stats["entries"] += 1
        if entry["id"] in ids:
            errors.append(f"duplicate Brand Pack catalog id={entry['id']}")
        ids.add(entry["id"])
        if entry["status"] == "active":
            stats["active"] += 1
            for alias in entry.get("aliases", []):
                key = alias.strip().casefold()
                previous = active_aliases.get(key)
                if previous and previous != entry["id"]:
                    errors.append(f"active alias collision alias={alias!r} packs={previous},{entry['id']}")
                active_aliases[key] = entry["id"]

        pack_path = ROOT / entry["pack_path"]
        if not pack_path.exists():
            errors.append(f"catalog pack missing id={entry['id']} path={entry['pack_path']}")
            continue
        pack = load(pack_path)
        for error in Draft202012Validator(brand_schema).iter_errors(pack):
            errors.append(f"brand pack {entry['id']}: {error.message}")
        if pack.get("id") != entry["id"]:
            errors.append(f"brand pack id mismatch catalog={entry['id']} file={pack.get('id')}")
        if pack.get("family") != entry["family"]:
            errors.append(f"brand pack family mismatch id={entry['id']} catalog={entry['family']} file={pack.get('family')}")

        origin = entry["origin"]
        stats[origin["type"]] = stats.get(origin["type"], 0) + 1
        if origin["type"] == "validated_fixture":
            source_ref = origin.get("source_ref")
            if not source_ref:
                errors.append(f"validated_fixture origin missing source_ref id={entry['id']}")
            else:
                fixture_pack = ROOT / source_ref / "brand-pack.json"
                if not fixture_pack.exists():
                    errors.append(f"validated fixture brand pack missing id={entry['id']} source={source_ref}")
                elif load(fixture_pack) != pack:
                    errors.append(f"canonical Brand Pack drifted from validated fixture id={entry['id']}")

    required_aliases = {"商务蓝", "政务红", "科技绿"}
    missing_aliases = [alias for alias in required_aliases if alias.casefold() not in active_aliases]
    if missing_aliases:
        errors.append(f"generic scenario aliases missing from active catalog: {missing_aliases}")
    if stats["active"] < 8:
        errors.append(f"expected at least 8 active Brand Packs, got={stats['active']}")

    return errors, stats


def main() -> int:
    errors, stats = validate_all()
    if errors:
        print(f"FAIL brand catalog: {stats}")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"PASS brand catalog: {stats}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
