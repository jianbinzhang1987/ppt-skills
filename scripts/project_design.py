#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]


def load(path: Path):
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _validate(instance: dict, schema_name: str, label: str) -> list[str]:
    schema = load(ROOT / "schemas" / schema_name)
    errors = []
    for error in Draft202012Validator(schema).iter_errors(instance):
        where = ".".join(str(part) for part in error.absolute_path) or "<root>"
        errors.append(f"{label}:{where}: {error.message}")
    return errors


def _catalog_entry_for(deck: dict):
    catalog = load(ROOT / "catalog" / "brand-pack-catalog.json")
    active = [entry for entry in catalog.get("entries", []) if entry.get("status") == "active"]
    brand_request = deck.get("brand", {})
    pack_ref = brand_request.get("pack_ref")
    family = brand_request.get("family")

    if pack_ref:
        needle = pack_ref.strip().casefold()
        matches = []
        for entry in active:
            if entry["id"].casefold() == needle:
                matches.append(entry)
                continue
            aliases = {str(alias).strip().casefold() for alias in entry.get("aliases", [])}
            if needle in aliases:
                matches.append(entry)
        if len(matches) == 1:
            return matches[0], []
        if not matches:
            return None, [f"Brand Pack pack_ref={pack_ref!r} is not present in the active catalog"]
        return None, [f"Brand Pack pack_ref={pack_ref!r} is ambiguous across active catalog entries"]

    if family:
        matches = [entry for entry in active if entry.get("family") == family]
        if len(matches) == 1:
            return matches[0], []
        if not matches:
            return None, [f"Brand Pack family={family!r} is not present in the active catalog"]
        return None, [
            f"Brand Pack family={family!r} has {len(matches)} active variants; select an exact pack_ref before compilation"
        ]

    return None, ["Deck Brief has no brand.pack_ref/family; explicit Brand Pack selection is required before compilation"]


def resolve_project_brand(fixture: Path):
    fixture = Path(fixture)
    deck = load(fixture / "deck-brief.json")
    local_path = fixture / "brand-pack.json"

    if local_path.exists():
        brand = load(local_path)
        errors = _validate(brand, "brand-pack.schema.json", "brand-pack")
        requested = deck.get("brand", {})
        if requested.get("pack_ref") and requested["pack_ref"] != brand.get("id"):
            errors.append(
                f"Brand Pack override id={brand.get('id')} conflicts with Deck Brief pack_ref={requested['pack_ref']}"
            )
        if requested.get("family") and requested["family"] != brand.get("family"):
            errors.append(
                f"Brand Pack override family={brand.get('family')} conflicts with Deck Brief family={requested['family']}"
            )
        return brand if not errors else None, "project_override", errors

    entry, errors = _catalog_entry_for(deck)
    if errors:
        return None, "catalog", errors
    pack_path = ROOT / entry["pack_path"]
    if not pack_path.exists():
        return None, "catalog", [f"Catalog Brand Pack file is missing: {entry['pack_path']}"]
    brand = load(pack_path)
    errors = _validate(brand, "brand-pack.schema.json", "brand-pack")
    if brand.get("id") != entry.get("id"):
        errors.append(f"Catalog Brand Pack id mismatch entry={entry.get('id')} file={brand.get('id')}")
    if brand.get("family") != entry.get("family"):
        errors.append(
            f"Catalog Brand Pack family mismatch entry={entry.get('family')} file={brand.get('family')}"
        )
    return brand if not errors else None, "catalog", errors


def resolve_project_lock(fixture: Path, brand: dict | None = None):
    fixture = Path(fixture)
    deck = load(fixture / "deck-brief.json")
    if brand is None:
        brand, _, brand_errors = resolve_project_brand(fixture)
        if brand_errors:
            return None, "compiled", brand_errors

    local_path = fixture / "deck-lock.json"
    if local_path.exists():
        lock = load(local_path)
        errors = _validate(lock, "deck-lock.schema.json", "deck-lock")
        if lock.get("deck_id") != deck.get("deck_id"):
            errors.append(
                f"Deck Lock deck_id={lock.get('deck_id')} conflicts with Deck Brief deck_id={deck.get('deck_id')}"
            )
        if lock.get("brand_pack_ref") != brand.get("id"):
            errors.append(
                f"Deck Lock brand_pack_ref={lock.get('brand_pack_ref')} conflicts with resolved Brand Pack id={brand.get('id')}"
            )
        if lock.get("design_language", {}).get("family") != brand.get("family"):
            errors.append(
                "Deck Lock design_language.family conflicts with resolved Brand Pack family"
            )
        return lock if not errors else None, "project_override", errors

    from compile_deck_lock import compile_deck_lock

    policy = load(ROOT / "catalog" / "deck-lock-policy.json")
    lock, errors = compile_deck_lock(deck, brand, policy)
    return lock if not errors else None, "compiled", errors


def require_project_brand(fixture: Path):
    brand, _, errors = resolve_project_brand(fixture)
    if errors:
        raise ValueError("project brand resolution failed: " + "; ".join(errors))
    return brand


def require_project_design(fixture: Path):
    result = resolve_project_design(fixture)
    if result["status"] != "resolved":
        raise ValueError("project design resolution failed: " + "; ".join(result["errors"]))
    return result


def resolve_project_design(fixture: Path):
    brand, brand_source, brand_errors = resolve_project_brand(fixture)
    if brand_errors:
        return {
            "status": "failed",
            "brand": None,
            "deck_lock": None,
            "brand_source": brand_source,
            "lock_source": None,
            "errors": brand_errors,
        }
    lock, lock_source, lock_errors = resolve_project_lock(fixture, brand)
    errors = list(lock_errors)
    return {
        "status": "resolved" if not errors else "failed",
        "brand": brand if not errors else None,
        "deck_lock": lock if not errors else None,
        "brand_source": brand_source,
        "lock_source": lock_source,
        "errors": errors,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("fixture")
    args = parser.parse_args()
    fixture = Path(args.fixture)
    if not fixture.is_absolute():
        fixture = ROOT / fixture
    result = resolve_project_design(fixture)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "resolved" else 1


if __name__ == "__main__":
    raise SystemExit(main())
