#!/usr/bin/env python3
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path

from jsonschema import Draft202012Validator

from compile_deck_lock import compile_deck_lock
from resolve_brand_pack import resolve
from select_expressions import ROOT, load


def _catalog_entry(pack_id: str):
    catalog = load(ROOT / "catalog" / "brand-pack-catalog.json")
    for entry in catalog.get("entries", []):
        if entry.get("id") == pack_id:
            return entry
    raise ValueError(f"Brand Pack id={pack_id} is missing from catalog metadata")


def _caveats(entry: dict):
    origin = entry.get("origin", {})
    origin_type = origin.get("type")
    notes = []
    if origin_type == "curated":
        notes.append(
            "This is a generic curated design family, not an official third-party or government brand standard."
        )
    elif origin_type == "validated_fixture":
        notes.append(
            "This Brand Pack is validated against the repository fixture corpus; that does not make it an external corporate brand standard."
        )
    elif origin_type == "reference_reviewed":
        notes.append(
            "This Brand Pack was derived from reviewed reference evidence; reuse remains subject to the approved source/brand scope."
        )
    notes.append(
        "Theme preview describes design policy. Final slide quality still depends on narrative, proof, content density, assets, and layout compilation."
    )
    return notes


def build_preview(pack_ref: str, deck_brief: dict | None = None):
    selection = resolve(pack_ref=pack_ref)
    if selection["status"] != "resolved":
        raise ValueError(
            f"Theme preview requires one resolved Brand Pack; selection status={selection['status']} candidates={selection.get('candidates', [])}"
        )
    selected = selection["selected"]
    brand = selected["pack"]
    entry = _catalog_entry(selected["id"])
    visual = brand["visual_grammar"]
    composition = visual["composition"]
    hierarchy = visual["hierarchy"]
    charts = brand["data_visualization"]["charts"]
    imagery = brand["imagery"]

    preview = {
        "schema_version": "0.1.0",
        "status": "resolved",
        "pack": {
            "id": brand["id"],
            "family": brand["family"],
            "name": brand.get("identity", {}).get("name", brand["id"]),
            "status": entry["status"],
            "origin": entry["origin"],
            "aliases": list(entry.get("aliases", [])),
            "use_cases": list(entry.get("use_cases", [])),
            "delivery_modes": list(entry.get("delivery_modes", [])),
            "intent": entry["intent"],
        },
        "palette": [
            {"role": role, "color": color}
            for role, color in brand["tokens"]["colors"].items()
        ],
        "typography": copy.deepcopy(brand["tokens"]["typography"]),
        "signals": {
            "background": visual["backgrounds"]["dominant"],
            "whitespace": visual["whitespace"],
            "asymmetry": composition.get("asymmetry", "medium"),
            "card_usage": visual["container"].get("card_usage", "none"),
            "headline_dominance": hierarchy.get("headline_dominance", "medium"),
            "metric_scale": hierarchy.get("metric_scale", "normal"),
            "preferred_compositions": list(composition.get("preferred_families", [])),
            "discouraged_compositions": list(composition.get("discouraged_families", [])),
            "charts": copy.deepcopy(charts),
            "imagery": {
                "photography_preferred": list(imagery["photography"].get("preferred", [])),
                "photography_forbidden": list(imagery["photography"].get("forbidden", [])),
                "generated_allowed_roles": list(imagery["generated_images"].get("allowed_roles", [])),
                "generated_forbidden_roles": list(imagery["generated_images"].get("forbidden_roles", [])),
            },
            "iconography": copy.deepcopy(brand.get("iconography", {})),
            "language": copy.deepcopy(brand["language"]),
        },
        "caveats": _caveats(entry),
    }

    if deck_brief is not None:
        deck = copy.deepcopy(deck_brief)
        deck["brand"] = {"pack_ref": brand["id"], "family": brand["family"]}
        policy = load(ROOT / "catalog" / "deck-lock-policy.json")
        lock, errors = compile_deck_lock(deck, brand, policy)
        if errors:
            raise ValueError("Deck Lock preview compilation failed: " + "; ".join(errors))
        preview["deck_lock_preview"] = lock

    schema = load(ROOT / "schemas" / "theme-preview-manifest.schema.json")
    schema_errors = []
    for error in Draft202012Validator(schema).iter_errors(preview):
        where = ".".join(str(part) for part in error.absolute_path) or "<root>"
        schema_errors.append(f"{where}: {error.message}")
    if schema_errors:
        raise ValueError("theme preview schema invalid: " + "; ".join(schema_errors))
    return preview


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("pack_ref")
    parser.add_argument("--deck-brief")
    parser.add_argument("-o", "--output")
    args = parser.parse_args()
    deck = load(Path(args.deck_brief).expanduser().resolve()) if args.deck_brief else None
    preview = build_preview(args.pack_ref, deck)
    text = json.dumps(preview, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).expanduser().resolve().write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
