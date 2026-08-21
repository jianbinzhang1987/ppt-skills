#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from jsonschema import Draft202012Validator

from select_expressions import ROOT, load


def _lum(hex_value: str):
    raw = hex_value.lstrip("#")
    r, g, b = [int(raw[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _background_signal(profile: dict):
    observed = profile.get("observed", {}).get("background_colors", [])
    colors = [item["value"].upper() for item in observed]
    if not observed:
        return {"dominant": "unknown", "observed_colors": [], "confidence": "low"}
    dark = sum(item["count"] for item in observed if _lum(item["value"]) < 0.42)
    light = sum(item["count"] for item in observed if _lum(item["value"]) > 0.58)
    total = sum(item["count"] for item in observed)
    if dark / total >= 0.7:
        dominant = "dark"
    elif light / total >= 0.7:
        dominant = "light"
    else:
        dominant = "mixed"
    confidence = "high" if total == profile["package"]["slides"] else "medium"
    return {
        "dominant": dominant,
        "observed_colors": ["#" + value for value in colors[:8]],
        "confidence": confidence,
    }


def _whitespace_signal(profile: dict):
    slides = profile["slides"]
    average = sum(slide.get("occupied_area_estimate", 0) for slide in slides) / len(slides)
    if average <= 0.22:
        value = "very_high"
    elif average <= 0.38:
        value = "high"
    elif average <= 0.58:
        value = "medium"
    else:
        value = "low"
    return {
        "value": value,
        "confidence": "medium",
        "evidence": f"Average summed shape-area estimate={average:.3f}; overlap is not removed, so this is a structural signal rather than raster occupancy.",
    }


def _noise_signal(profile: dict):
    avg_shapes = profile["rhythm"]["average_shapes"]
    if avg_shapes < 8:
        value = "low"
    elif avg_shapes < 14:
        value = "medium"
    else:
        value = "high"
    return {
        "value": value,
        "confidence": "medium",
        "evidence": f"Average native object count per slide={avg_shapes:.2f}.",
    }


def _color_signals(profile: dict, backgrounds: dict):
    theme = profile.get("theme", {}).get("colors", {})
    observed = profile.get("observed", {}).get("colors", [])
    signals = []

    def add(role, value, confidence, evidence):
        if value and len(value) == 6:
            signals.append({"role": role, "value": "#" + value.upper(), "confidence": confidence, "evidence": evidence})

    add("brand_primary", theme.get("accent1"), "high" if theme.get("accent1") else "low", "Theme clrScheme accent1." if theme.get("accent1") else "")
    add("brand_accent", theme.get("accent2"), "high" if theme.get("accent2") else "low", "Theme clrScheme accent2." if theme.get("accent2") else "")

    dominant = backgrounds.get("dominant")
    if dominant == "dark":
        add("surface", backgrounds.get("observed_colors", [""])[0].lstrip("#") if backgrounds.get("observed_colors") else theme.get("dk1"), "high", "Most slides use an observed dark background.")
        add("text_primary", theme.get("lt1"), "medium", "Theme light1 is the strongest text-on-dark candidate.")
    elif dominant == "light":
        add("surface", backgrounds.get("observed_colors", [""])[0].lstrip("#") if backgrounds.get("observed_colors") else theme.get("lt1"), "high", "Most slides use an observed light background.")
        add("text_primary", theme.get("dk1"), "medium", "Theme dark1 is the strongest text-on-light candidate.")

    used = {signal["value"].lstrip("#") for signal in signals}
    for item in observed:
        value = item["value"].upper()
        if value in used:
            continue
        signals.append({
            "role": "observed_palette",
            "value": "#" + value,
            "confidence": "medium",
            "evidence": f"Explicit OOXML color observed {item['count']} time(s).",
        })
        if len(signals) >= 8:
            break
    return signals


def _typography(profile: dict):
    theme = profile.get("theme", {})
    observed = [item["value"] for item in profile.get("observed", {}).get("fonts", [])]
    result = {"observed_families": observed[:10]}
    major = theme.get("major_font")
    minor = theme.get("minor_font")
    if major:
        signal = {"value": major, "confidence": "high", "evidence": "Theme majorFont/latin."}
        result["display"] = signal
        result["title"] = dict(signal)
    elif observed:
        result["title"] = {"value": observed[0], "confidence": "medium", "evidence": "Most frequent explicit font in slide XML."}
        result["display"] = dict(result["title"])
    if minor:
        result["body"] = {"value": minor, "confidence": "high", "evidence": "Theme minorFont/latin."}
    elif observed:
        result["body"] = {"value": observed[0], "confidence": "medium", "evidence": "Most frequent explicit font in slide XML."}
    return result


def _layout_candidates(profile: dict):
    groups = defaultdict(list)
    for slide in profile["slides"]:
        groups[slide["geometry_signature"]].append(slide)
    candidates = []
    for signature, slides in sorted(groups.items(), key=lambda item: (-len(item[1]), item[0]))[:12]:
        n = len(slides)
        densities = sorted({slide["density"] for slide in slides})
        candidates.append({
            "id": f"reference-layout-{signature}",
            "geometry_signature": signature,
            "count": n,
            "example_slides": [slide["order"] for slide in slides[:6]],
            "density_modes": densities,
            "media_frequency": round(sum(1 for slide in slides if slide["picture_count"] > 0) / n, 4),
            "chart_frequency": round(sum(1 for slide in slides if slide["chart_count"] > 0) / n, 4),
        })
    return candidates


def derive(profile: dict):
    backgrounds = _background_signal(profile)
    color_signals = _color_signals(profile, backgrounds)
    typography = _typography(profile)
    layout_candidates = _layout_candidates(profile)
    unresolved = [
        "identity.name",
        "identity.logo_policy",
        "tokens.typography.weights",
        "tokens.spacing",
        "tokens.radius",
        "tokens.shadow_policy",
        "visual_grammar.composition_semantics",
        "visual_grammar.container_policy",
        "visual_grammar.hierarchy",
        "visual_grammar.background_role_policy",
        "data_visualization.chart_grammar",
        "data_visualization.table_grammar",
        "data_visualization.diagram_grammar",
        "imagery.photography_style",
        "imagery.generated_image_policy",
        "iconography.style",
        "language.tone",
        "language.title_style",
    ]
    high_evidence = 0
    if profile["confidence"]["theme"] == "high": high_evidence += 1
    if profile["confidence"]["typography"] == "high": high_evidence += 1
    if profile["confidence"]["color"] == "high": high_evidence += 1
    if profile["confidence"]["layout"] == "high": high_evidence += 1
    confidence = "high" if high_evidence >= 3 else "medium" if high_evidence >= 2 else "low"
    result = {
        "schema_version": "0.1.0",
        "source": {
            "deck_path": profile["source"]["path"],
            "deck_sha256": profile["source"]["sha256"],
        },
        "status": "usable_with_review" if confidence in {"medium", "high"} else "review_required",
        "brand_signals": {
            "colors": color_signals,
            "typography": typography,
            "backgrounds": backgrounds,
            "whitespace": _whitespace_signal(profile),
            "visual_noise": _noise_signal(profile),
        },
        "layout_candidates": layout_candidates,
        "unresolved_fields": unresolved,
        "guardrails": {
            "do_not_copy_content": True,
            "requires_brand_review": True,
            "reference_is_evidence_not_template": True,
        },
        "confidence": confidence,
    }
    schema = load(ROOT / "schemas" / "reference-design-profile.schema.json")
    errors = [error.message for error in Draft202012Validator(schema).iter_errors(result)]
    if errors:
        raise ValueError("reference design profile schema invalid: " + "; ".join(errors))
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("reference_deck_profile")
    parser.add_argument("-o", "--output")
    args = parser.parse_args()
    result = derive(load(Path(args.reference_deck_profile)))
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
