#!/usr/bin/env python3
from __future__ import annotations

from jsonschema import Draft202012Validator

from select_expressions import ROOT, load


def _schema_errors(instance, schema_name: str, label: str):
    schema = load(ROOT / "schemas" / schema_name)
    errors = []
    for error in Draft202012Validator(schema).iter_errors(instance):
        where = ".".join(str(part) for part in error.absolute_path) or "<root>"
        errors.append(f"{label}:{where}: {error.message}")
    return errors


def validate_all():
    errors = []
    deck_lock_policy = load(ROOT / "catalog" / "deck-lock-policy.json")
    visual_policy = load(ROOT / "catalog" / "visual-planner-policy.json")

    errors.extend(
        _schema_errors(deck_lock_policy, "deck-lock-policy.schema.json", "deck-lock-policy")
    )
    errors.extend(
        _schema_errors(visual_policy, "visual-planner-policy.schema.json", "visual-planner-policy")
    )

    expected_delivery = {"live_stage", "meeting", "readable_deck", "document", "classroom", "hybrid"}
    if set(deck_lock_policy.get("delivery", {})) != expected_delivery:
        errors.append(
            f"deck-lock-policy delivery modes mismatch expected={sorted(expected_delivery)} actual={sorted(deck_lock_policy.get('delivery', {}))}"
        )
    expected_whitespace = {"low", "medium", "high", "very_high"}
    if set(deck_lock_policy.get("whitespace", {})) != expected_whitespace:
        errors.append("deck-lock-policy must define all whitespace levels")
    if set(visual_policy.get("whitespace", {})) != expected_whitespace:
        errors.append("visual-planner-policy must define all whitespace levels")
    if set(visual_policy.get("asymmetry", {})) != {"low", "medium", "high"}:
        errors.append("visual-planner-policy must define low/medium/high asymmetry")

    rank = visual_policy.get("preferred_rank", {})
    if rank.get("max_bonus", 0) < rank.get("min_bonus", 0):
        errors.append("visual-planner-policy preferred_rank.max_bonus must be >= min_bonus")

    return errors, {
        "deck_lock_policy": deck_lock_policy.get("policy_version"),
        "visual_planner_policy": visual_policy.get("policy_version"),
        "delivery_modes": len(deck_lock_policy.get("delivery", {})),
    }


def main() -> int:
    errors, stats = validate_all()
    if errors:
        print(f"FAIL design policies: {stats}")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"PASS design policies: {stats}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
