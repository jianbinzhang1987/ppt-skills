#!/usr/bin/env python3
from __future__ import annotations

from build_theme_preview import build_preview
from compare_themes import compare
from select_expressions import ROOT, load


def validate_all():
    errors = []
    passed = 0
    total = 6
    deck = load(ROOT / "fixtures" / "ceo-strategy" / "deck-brief.json")

    aliases = [
        ("商务蓝", "business_blue_v1"),
        ("政务红", "government_red_v1"),
        ("科技绿", "technology_green_v1"),
    ]
    for alias, expected_id in aliases:
        preview = build_preview(alias, deck)
        if (
            preview["pack"]["id"] != expected_id
            or preview["deck_lock_preview"]["brand_pack_ref"] != expected_id
            or not any("generic curated" in note for note in preview["caveats"])
        ):
            errors.append(f"theme preview failed alias={alias}: {preview}")
        else:
            passed += 1

    comparison = compare([alias for alias, _ in aliases], deck)
    required_distinct = {
        "primary_color",
        "accent_color",
        "whitespace",
        "asymmetry",
        "preferred_compositions_top3",
    }
    if set(comparison["pack_ids"]) != {expected for _, expected in aliases}:
        errors.append(f"theme comparison resolved wrong pack ids: {comparison['pack_ids']}")
    elif not required_distinct.issubset(set(comparison["distinct_dimensions"])):
        errors.append(
            f"theme comparison did not expose expected structural differences: {comparison['distinct_dimensions']}"
        )
    else:
        passed += 1

    validated_preview = build_preview("executive_consulting_v1")
    if not any("repository fixture corpus" in note for note in validated_preview["caveats"]):
        errors.append("validated-fixture theme preview did not disclose its validation scope")
    else:
        passed += 1

    try:
        compare(["商务蓝", "business_blue_v1"], deck)
    except ValueError as exc:
        if "duplicate" not in str(exc):
            errors.append(f"duplicate theme comparison failed for wrong reason: {exc}")
        else:
            passed += 1
    else:
        errors.append("duplicate resolved theme ids should be rejected")

    return errors, {"passed": passed, "total": total, "themes": 3}


def main() -> int:
    errors, stats = validate_all()
    if errors:
        print(f"FAIL theme preview/comparison: {stats['passed']}/{stats['total']}")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"PASS theme preview/comparison: {stats['passed']}/{stats['total']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
