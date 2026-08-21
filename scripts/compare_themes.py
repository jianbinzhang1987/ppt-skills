#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from jsonschema import Draft202012Validator

from build_theme_preview import build_preview
from select_expressions import ROOT, load


def _color(preview: dict, role: str):
    for item in preview["palette"]:
        if item["role"] == role:
            return item["color"]
    return None


def _dimension_values(previews: list[dict], getter):
    return {preview["pack"]["id"]: getter(preview) for preview in previews}


def compare(pack_refs: list[str], deck_brief: dict | None = None):
    if len(pack_refs) < 2:
        raise ValueError("Theme comparison requires at least two pack references")
    previews = [build_preview(pack_ref, deck_brief) for pack_ref in pack_refs]
    pack_ids = [preview["pack"]["id"] for preview in previews]
    if len(set(pack_ids)) != len(pack_ids):
        raise ValueError("Theme comparison resolved duplicate Brand Pack ids")

    dimensions = [
        ("primary_color", lambda p: _color(p, "brand_primary")),
        ("accent_color", lambda p: _color(p, "brand_accent")),
        ("background", lambda p: p["signals"]["background"]),
        ("whitespace", lambda p: p["signals"]["whitespace"]),
        ("asymmetry", lambda p: p["signals"]["asymmetry"]),
        ("card_usage", lambda p: p["signals"]["card_usage"]),
        ("headline_dominance", lambda p: p["signals"]["headline_dominance"]),
        ("metric_scale", lambda p: p["signals"]["metric_scale"]),
        ("preferred_compositions_top3", lambda p: p["signals"]["preferred_compositions"][:3]),
        ("chart_gridlines", lambda p: p["signals"]["charts"].get("gridlines")),
        ("chart_legend", lambda p: p["signals"]["charts"].get("legend")),
        ("title_style", lambda p: p["signals"]["language"].get("title_style")),
    ]
    if deck_brief is not None:
        dimensions.extend([
            ("body_density", lambda p: p["deck_lock_preview"]["typography"]["body_density"]),
            ("min_body_font_pt", lambda p: p["deck_lock_preview"]["typography"]["min_body_font_pt"]),
            ("max_consecutive_dense", lambda p: p["deck_lock_preview"]["rhythm"]["max_consecutive_dense"]),
        ])

    rows = []
    distinct = []
    same = []
    for name, getter in dimensions:
        values = _dimension_values(previews, getter)
        normalized = {json.dumps(value, ensure_ascii=False, sort_keys=True) for value in values.values()}
        varies = len(normalized) > 1
        rows.append({"dimension": name, "values": values, "varies": varies})
        (distinct if varies else same).append(name)

    result = {
        "schema_version": "0.1.0",
        **({"deck_id": deck_brief["deck_id"]} if deck_brief else {}),
        "pack_ids": pack_ids,
        "dimensions": rows,
        "distinct_dimensions": distinct,
        "same_dimensions": same,
    }
    schema = load(ROOT / "schemas" / "theme-comparison.schema.json")
    errors = []
    for error in Draft202012Validator(schema).iter_errors(result):
        where = ".".join(str(part) for part in error.absolute_path) or "<root>"
        errors.append(f"{where}: {error.message}")
    if errors:
        raise ValueError("theme comparison schema invalid: " + "; ".join(errors))
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("pack_refs", nargs="+")
    parser.add_argument("--deck-brief")
    parser.add_argument("-o", "--output")
    args = parser.parse_args()
    deck = load(Path(args.deck_brief).expanduser().resolve()) if args.deck_brief else None
    result = compare(args.pack_refs, deck)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).expanduser().resolve().write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
