#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from jsonschema import Draft202012Validator

from diagnostics import make_diagnostic
from rendered_output_qa import qa_pptx
from select_expressions import ROOT, load


def _expected_background(brand: dict, role: str):
    backgrounds = brand.get("visual_grammar", {}).get("backgrounds", {})
    dark_roles = set(backgrounds.get("dark_slide_roles", []))
    if role in dark_roles:
        return "dark"
    dominant = backgrounds.get("dominant")
    return dominant if dominant in {"dark", "light"} else None


def _whitespace_bounds(level: str | None):
    return {
        "very_high": (0.025, 0.38),
        "high": (0.03, 0.46),
        "medium": (0.035, 0.58),
        "low": (0.04, 0.72),
    }.get(level or "medium", (0.03, 0.58))


def _dimension_penalty(code: str):
    return {
        "BRAND_CONFLICT": ("brand", 18),
        "DENSITY_CONFLICT": ("whitespace", 12),
        "VISUAL_NOISE": ("whitespace", 10),
        "VISUAL_HIERARCHY": ("hierarchy", 16),
        "REGION_EMPTY": ("hierarchy", 18),
        "VISUAL_BALANCE": ("balance", 10),
        "DECK_REPETITION": ("rhythm", 14),
        "RHYTHM_OVERLOAD": ("rhythm", 12),
        "RENDER_OVERFLOW": ("render_integrity", 14),
    }.get(code, ("render_integrity", 8))


def _diag(deck_id, slide_id, code, owner, message, details, strategy, target_owner=None, severity="warning"):
    artifact = {"deck_id": deck_id}
    if slide_id:
        artifact["slide_id"] = slide_id
    return make_diagnostic(
        code=code,
        severity=severity,
        owner=owner,
        message=message,
        artifact=artifact,
        details=details,
        repair={
            "strategy": strategy,
            "target_owner": target_owner or owner,
            "notes": message,
        },
    )


def critique(pptx_path: Path, compiled_deck_path: Path, brand_pack_path: Path):
    deck = load(compiled_deck_path)
    brand = load(brand_pack_path)
    render = qa_pptx(pptx_path, compiled_deck_path)
    deck_id = deck["deck_id"]

    if render["status"] == "environment_blocked":
        return {
            "schema_version": "0.1.0",
            "deck_id": deck_id,
            "status": "environment_blocked",
            "score": 0,
            "render_qa_status": render["status"],
            "dimensions": {k: 0 for k in ("render_integrity", "brand", "whitespace", "hierarchy", "balance", "rhythm")},
            "slides": [],
            "diagnostics": [],
            "environment": render.get("environment", {}),
        }

    diagnostics = []
    dimensions = {k: 100.0 for k in ("render_integrity", "brand", "whitespace", "hierarchy", "balance", "rhythm")}
    slides_by_order = {slide["order"]: slide for slide in deck.get("slides", [])}
    slide_rows = []

    if render["status"] == "failed":
        dimensions["render_integrity"] = 0.0
        for message in render.get("errors", []):
            diagnostics.append(_diag(deck_id, None, "RENDER_OVERFLOW", "renderer", message, {}, "repair_renderer", severity="error"))

    whitespace_level = brand.get("visual_grammar", {}).get("whitespace", "medium")
    min_activity, max_activity = _whitespace_bounds(whitespace_level)
    symmetry = brand.get("visual_grammar", {}).get("composition", {}).get("symmetry")
    asymmetry = brand.get("visual_grammar", {}).get("composition", {}).get("asymmetry")
    visual_noise = brand.get("visual_grammar", {}).get("visual_noise", "medium")

    for report in render.get("slides", []):
        order = report["slide"]
        slide = slides_by_order.get(order, {})
        slide_id = slide.get("slide_id", f"s{order:02d}")
        family = slide.get("expression", {}).get("family")
        composition = slide.get("expression", {}).get("composition_family")
        role = slide.get("role", "")
        codes = []
        page_activity = float(report.get("page_activity", 0))
        luminance = float(report.get("background_luminance", 0.5))
        balance = float(report.get("visual_balance", 0))
        region_activity = report.get("region_activity", {})

        expected_bg = _expected_background(brand, role)
        if expected_bg == "dark" and luminance > 0.48:
            diagnostics.append(_diag(
                deck_id, slide_id, "BRAND_CONFLICT", "brand",
                "Rendered background is too light for a dark-background brand/role.",
                {"background_luminance": luminance, "expected": "dark"},
                "repair_brand_lock", "brand",
            )); codes.append("BRAND_CONFLICT")
        elif expected_bg == "light" and luminance < 0.52:
            diagnostics.append(_diag(
                deck_id, slide_id, "BRAND_CONFLICT", "brand",
                "Rendered background is too dark for a light-background brand/role.",
                {"background_luminance": luminance, "expected": "light"},
                "repair_brand_lock", "brand",
            )); codes.append("BRAND_CONFLICT")

        if composition != "full_bleed" and page_activity > max_activity:
            diagnostics.append(_diag(
                deck_id, slide_id, "DENSITY_CONFLICT", "visual",
                "Rendered page is visually denser than the Brand Pack whitespace target.",
                {"page_activity": page_activity, "max_activity": max_activity, "whitespace": whitespace_level},
                "reflow", "layout",
            )); codes.append("DENSITY_CONFLICT")
        elif family not in {"statement", "decision_summary"} and page_activity < min_activity:
            diagnostics.append(_diag(
                deck_id, slide_id, "REGION_EMPTY", "visual",
                "Rendered page appears under-filled for an evidence-bearing expression.",
                {"page_activity": page_activity, "min_activity": min_activity, "expression_family": family},
                "reflow", "layout",
            )); codes.append("REGION_EMPTY")

        headline_activity = region_activity.get("headline", {}).get("activity")
        if slide.get("claim") and headline_activity is not None and headline_activity < 0.004:
            diagnostics.append(_diag(
                deck_id, slide_id, "VISUAL_HIERARCHY", "visual",
                "Claim exists but rendered headline region has almost no visual activity.",
                {"headline_activity": headline_activity},
                "reflow", "layout",
            )); codes.append("VISUAL_HIERARCHY")

        primary_activity = region_activity.get("primary", {}).get("activity")
        if family in {"chart", "diagram", "timeline", "matrix", "framework", "metric", "document", "annotated_figure", "screenshot", "product_hero"}:
            if primary_activity is not None and primary_activity < 0.01:
                diagnostics.append(_diag(
                    deck_id, slide_id, "REGION_EMPTY", "visual",
                    "Primary expression region is nearly empty after rendering.",
                    {"primary_activity": primary_activity, "expression_family": family},
                    "reselect_expression" if family in {"chart", "diagram", "timeline", "matrix"} else "reflow",
                    "visual",
                )); codes.append("REGION_EMPTY")

        balance_limit = 0.58 if composition in {"split", "matrix"} else 0.78
        if symmetry == "high":
            balance_limit = min(balance_limit, 0.42)
        elif asymmetry == "high":
            balance_limit = max(balance_limit, 0.82)
        if abs(balance) > balance_limit:
            diagnostics.append(_diag(
                deck_id, slide_id, "VISUAL_BALANCE", "visual",
                "Rendered visual mass is excessively concentrated on one side for the selected composition/brand grammar.",
                {"visual_balance": balance, "limit": balance_limit, "composition": composition},
                "fallback_variant", "layout",
            )); codes.append("VISUAL_BALANCE")

        if report.get("edge_activity", 0) > 0.62 and composition != "full_bleed":
            diagnostics.append(_diag(
                deck_id, slide_id, "RENDER_OVERFLOW", "renderer",
                "High edge activity suggests crop, overflow, or unintended full-width bands.",
                {"edge_activity": report.get("edge_activity"), "composition": composition},
                "repair_renderer", "renderer",
            )); codes.append("RENDER_OVERFLOW")

        if visual_noise == "low" and report.get("dynamic_range", 0) > 245 and page_activity > max_activity * 0.9:
            diagnostics.append(_diag(
                deck_id, slide_id, "VISUAL_NOISE", "visual",
                "High tonal spread combined with high occupancy may violate the low-noise brand grammar.",
                {"dynamic_range": report.get("dynamic_range"), "page_activity": page_activity},
                "reflow", "visual",
            )); codes.append("VISUAL_NOISE")

        similarity = report.get("adjacent_similarity")
        if similarity is not None and similarity > 0.985:
            diagnostics.append(_diag(
                deck_id, slide_id, "DECK_REPETITION", "deck",
                "This slide is almost visually identical to the previous rendered slide.",
                {"adjacent_similarity": similarity, "previous_order": order - 1},
                "repair_deck_rhythm", "deck",
            )); codes.append("DECK_REPETITION")

        slide_penalty = 0
        for code in set(codes):
            _, penalty = _dimension_penalty(code)
            slide_penalty += penalty
        slide_rows.append({
            "slide_id": slide_id,
            "order": order,
            "score": max(0, round(100 - slide_penalty, 1)),
            "metrics": {
                "page_activity": page_activity,
                "background_luminance": luminance,
                "visual_balance": balance,
                "edge_activity": report.get("edge_activity", 0),
                "headline_activity": headline_activity,
                "primary_activity": primary_activity,
                "adjacent_similarity": similarity,
            },
            "diagnostic_codes": sorted(set(codes)),
        })

    compositions = [slide.get("expression", {}).get("composition_family") for slide in deck.get("slides", [])]
    streak_family = None
    streak_start = 0
    streak_len = 0
    best_streak = (None, 0, 0)
    for i, family in enumerate(compositions, 1):
        if family == streak_family:
            streak_len += 1
        else:
            streak_family = family
            streak_start = i
            streak_len = 1
        if streak_len > best_streak[1]:
            best_streak = (family, streak_len, streak_start)
    if best_streak[1] >= 4:
        diagnostics.append(_diag(
            deck_id, None, "RHYTHM_OVERLOAD", "deck",
            "Too many consecutive slides use the same composition family.",
            {"composition_family": best_streak[0], "streak": best_streak[1], "start_order": best_streak[2]},
            "repair_deck_rhythm", "deck",
        ))

    counts = Counter(compositions)
    if compositions:
        family, count = counts.most_common(1)[0]
        share = count / len(compositions)
        if len(compositions) >= 8 and share > 0.72:
            diagnostics.append(_diag(
                deck_id, None, "DECK_REPETITION", "deck",
                "A single composition family dominates the deck and may make the visual rhythm feel templated.",
                {"composition_family": family, "share": round(share, 3), "count": count},
                "repair_deck_rhythm", "deck",
            ))

    for diagnostic in diagnostics:
        dimension, penalty = _dimension_penalty(diagnostic["code"])
        severity_factor = 2 if diagnostic["severity"] in {"error", "fatal"} else 1
        dimensions[dimension] = max(0, dimensions[dimension] - penalty * severity_factor)

    weights = {
        "render_integrity": 0.24,
        "brand": 0.16,
        "whitespace": 0.16,
        "hierarchy": 0.18,
        "balance": 0.10,
        "rhythm": 0.16,
    }
    score = round(sum(dimensions[k] * w for k, w in weights.items()), 1)
    has_errors = any(d["severity"] in {"error", "fatal"} for d in diagnostics)
    has_actionable_warnings = bool(diagnostics)
    if has_errors or render["status"] == "failed":
        status = "failed"
    elif has_actionable_warnings:
        status = "repair_required"
    elif render["status"] == "pass_with_warnings":
        status = "pass_with_warnings"
    else:
        status = "pass"

    result = {
        "schema_version": "0.1.0",
        "deck_id": deck_id,
        "status": status,
        "score": score,
        "render_qa_status": render["status"],
        "dimensions": {k: round(v, 1) for k, v in dimensions.items()},
        "slides": slide_rows,
        "diagnostics": diagnostics,
        "environment": render.get("environment", {}),
    }
    validator = Draft202012Validator(load(ROOT / "schemas" / "visual-critic-report.schema.json"))
    schema_errors = [error.message for error in validator.iter_errors(result)]
    if schema_errors:
        raise ValueError("visual critic report schema invalid: " + "; ".join(schema_errors))
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("pptx")
    parser.add_argument("compiled_deck")
    parser.add_argument("brand_pack")
    parser.add_argument("-o", "--output")
    args = parser.parse_args()
    report = critique(
        Path(args.pptx).expanduser().resolve(),
        Path(args.compiled_deck).expanduser().resolve(),
        Path(args.brand_pack).expanduser().resolve(),
    )
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
    else:
        print(text)
    return 1 if report["status"] == "failed" else 0


if __name__ == "__main__":
    raise SystemExit(main())
