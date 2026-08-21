#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from jsonschema import Draft202012Validator

from select_expressions import ROOT, load


def _validate(instance, schema_path: Path, label: str) -> list[str]:
    schema = load(schema_path)
    errors = []
    for error in Draft202012Validator(schema).iter_errors(instance):
        where = ".".join(str(part) for part in error.absolute_path) or "<root>"
        errors.append(f"{label}:{where}: {error.message}")
    return errors


def _chart_system(charts: dict) -> str:
    palette = charts.get("palette_mode", "brand")
    gridlines = charts.get("gridlines", "minimal")
    return f"{palette}_data_{gridlines}_grid"


def compile_deck_lock(deck: dict, brand: dict, policy: dict) -> tuple[dict | None, list[str]]:
    errors = []
    errors.extend(_validate(deck, ROOT / "schemas" / "deck-brief.schema.json", "deck-brief"))
    errors.extend(_validate(brand, ROOT / "schemas" / "brand-pack.schema.json", "brand-pack"))
    errors.extend(_validate(policy, ROOT / "schemas" / "deck-lock-policy.schema.json", "deck-lock-policy"))
    if errors:
        return None, errors

    requested_pack = deck.get("brand", {}).get("pack_ref")
    requested_family = deck.get("brand", {}).get("family")
    if requested_pack and requested_pack != brand["id"]:
        errors.append(
            f"brand mismatch: deck requests pack_ref={requested_pack} but compiler received brand={brand['id']}"
        )
    if requested_family and requested_family != brand["family"]:
        errors.append(
            f"brand mismatch: deck requests family={requested_family} but compiler received family={brand['family']}"
        )
    if errors:
        return None, errors

    delivery_mode = deck["delivery"]["mode"]
    delivery_policy = policy.get("delivery", {}).get(delivery_mode)
    if not delivery_policy:
        return None, [f"deck-lock-policy has no delivery policy for mode={delivery_mode}"]

    visual = brand["visual_grammar"]
    whitespace = visual["whitespace"]
    whitespace_policy = policy.get("whitespace", {}).get(whitespace)
    if not whitespace_policy:
        return None, [f"deck-lock-policy has no whitespace policy for value={whitespace}"]

    charts = brand["data_visualization"]["charts"]
    legend_style = charts.get("legend", "standard")
    direct_labels = policy.get("legend", {}).get(legend_style)
    if direct_labels is None:
        return None, [f"deck-lock-policy has no legend mapping for style={legend_style}"]

    composition = visual["composition"]
    backgrounds = visual["backgrounds"]
    iconography = brand.get("iconography") or {}
    container = visual.get("container") or {}

    lock = {
        "schema_version": "0.1.0",
        "deck_id": deck["deck_id"],
        "brand_pack_ref": brand["id"],
        "design_language": {
            "family": brand["family"],
        },
        "canvas": {
            "aspect_ratio": deck.get("constraints", {}).get("aspect_ratio", "16:9"),
            "dominant_background": backgrounds["dominant"],
            "section_dark_allowed": bool(backgrounds.get("dark_slide_roles")),
        },
        "typography": {
            "title_mode": brand["language"]["title_style"],
            "max_title_lines": delivery_policy["max_title_lines"],
            "body_density": whitespace_policy["body_density"],
            "min_body_font_pt": delivery_policy["min_body_font_pt"],
        },
        "composition": {
            "asymmetry": composition.get("asymmetry", "medium"),
            "whitespace": whitespace,
            "preferred_families": list(composition.get("preferred_families", [])),
            "forbidden_families": list(composition.get("discouraged_families", [])),
        },
        "data_visualization": {
            "chart_system": _chart_system(charts),
            "direct_labels": direct_labels,
            "gridlines": charts.get("gridlines", "minimal"),
            "three_d": False,
        },
        "rhythm": {
            "max_consecutive_dense": delivery_policy["max_consecutive_dense"],
            "target_breathe_ratio": whitespace_policy["target_breathe_ratio"],
        },
        "repetition": {
            "max_same_composition_consecutive": delivery_policy["max_same_composition_consecutive"],
            "controlled_diversity": True,
        },
    }

    if container.get("card_usage") is not None:
        lock["container"] = {"card_usage": container["card_usage"]}
    if iconography.get("usage") is not None:
        lock["iconography"] = {
            "usage": iconography["usage"],
            "system": iconography.get("style", "unspecified"),
        }

    lock_errors = _validate(lock, ROOT / "schemas" / "deck-lock.schema.json", "deck-lock")
    if lock_errors:
        return None, lock_errors
    return lock, []


def compile_paths(deck_path: Path, brand_path: Path, policy_path: Path | None = None):
    policy_path = policy_path or ROOT / "catalog" / "deck-lock-policy.json"
    return compile_deck_lock(load(deck_path), load(brand_path), load(policy_path))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("deck_brief")
    parser.add_argument("brand_pack")
    parser.add_argument("--policy", default=str(ROOT / "catalog" / "deck-lock-policy.json"))
    parser.add_argument("--output")
    args = parser.parse_args()

    lock, errors = compile_paths(
        Path(args.deck_brief).expanduser().resolve(),
        Path(args.brand_pack).expanduser().resolve(),
        Path(args.policy).expanduser().resolve(),
    )
    if errors:
        print("FAIL deck lock compiler")
        for error in errors:
            print(f"- {error}")
        return 1

    rendered = json.dumps(lock, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).expanduser().resolve().write_text(rendered + "\n", encoding="utf-8")
    else:
        print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
