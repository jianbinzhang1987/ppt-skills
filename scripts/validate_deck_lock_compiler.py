#!/usr/bin/env python3
from __future__ import annotations

import copy
from pathlib import Path

from compile_deck_lock import compile_deck_lock
from select_expressions import ROOT, load


def validate_all():
    errors = []
    policy = load(ROOT / "catalog" / "deck-lock-policy.json")
    fixture_dirs = sorted(
        p for p in (ROOT / "fixtures").iterdir()
        if p.is_dir() and (p / "deck-brief.json").exists()
    )
    compiled = 0

    for fixture in fixture_dirs:
        deck = load(fixture / "deck-brief.json")
        pack_ref = deck.get("brand", {}).get("pack_ref")
        if not pack_ref:
            errors.append(f"{fixture.name}: deck brief has no brand.pack_ref")
            continue
        brand_path = ROOT / "catalog" / "brand-packs" / f"{pack_ref}.json"
        if not brand_path.exists():
            errors.append(f"{fixture.name}: canonical brand pack missing: {brand_path.name}")
            continue
        brand = load(brand_path)
        lock, lock_errors = compile_deck_lock(deck, brand, policy)
        if lock_errors:
            errors.extend(f"{fixture.name}: {message}" for message in lock_errors)
            continue
        if lock["deck_id"] != deck["deck_id"]:
            errors.append(f"{fixture.name}: deck_id not preserved")
        if lock["brand_pack_ref"] != brand["id"]:
            errors.append(f"{fixture.name}: brand_pack_ref not frozen to exact pack id")
        if lock["design_language"]["family"] != brand["family"]:
            errors.append(f"{fixture.name}: design family mismatch")
        if lock["canvas"]["dominant_background"] != brand["visual_grammar"]["backgrounds"]["dominant"]:
            errors.append(f"{fixture.name}: background was not derived from Brand Pack")
        if lock["composition"]["whitespace"] != brand["visual_grammar"]["whitespace"]:
            errors.append(f"{fixture.name}: whitespace was not derived from Brand Pack")
        if "beats" in lock.get("rhythm", {}):
            errors.append(f"{fixture.name}: Deck Lock Compiler must not invent rhythm beats")
        compiled += 1

    base_deck = load(ROOT / "fixtures" / "ceo-strategy" / "deck-brief.json")
    wrong_brand = load(ROOT / "catalog" / "brand-packs" / "government_red_v1.json")
    _, mismatch_errors = compile_deck_lock(base_deck, wrong_brand, policy)
    if not mismatch_errors or not any("brand mismatch" in item for item in mismatch_errors):
        errors.append("brand mismatch case should be rejected")

    no_brand_deck = copy.deepcopy(base_deck)
    no_brand_deck.pop("brand", None)
    lock, no_brand_errors = compile_deck_lock(no_brand_deck, wrong_brand, policy)
    if no_brand_errors:
        errors.append(f"brand-unbound deck should accept explicitly supplied reviewed pack: {no_brand_errors}")
    elif lock["brand_pack_ref"] != wrong_brand["id"]:
        errors.append("brand-unbound deck did not freeze supplied reviewed pack")

    return errors, {"fixtures": len(fixture_dirs), "compiled": compiled, "cases": len(fixture_dirs) + 2}


def main() -> int:
    errors, stats = validate_all()
    if errors:
        print(f"FAIL Deck Lock Compiler: {stats}")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"PASS Deck Lock Compiler: {stats}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
