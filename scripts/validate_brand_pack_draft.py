#!/usr/bin/env python3
from __future__ import annotations

import copy

from build_brand_pack_draft import build


def _design():
    return {
        "schema_version": "0.1.0",
        "source": {"deck_path": "/tmp/reference.pptx", "deck_sha256": "a" * 64},
        "status": "usable_with_review",
        "brand_signals": {
            "colors": [
                {"role": "brand_primary", "value": "#2255AA", "confidence": "high", "evidence": "theme accent1"},
                {"role": "brand_accent", "value": "#66CCEE", "confidence": "medium", "evidence": "theme accent2"},
                {"role": "surface", "value": "#101820", "confidence": "high", "evidence": "observed background"},
                {"role": "text_primary", "value": "#F5F7FA", "confidence": "medium", "evidence": "theme light1"},
                {"role": "observed_palette", "value": "#7A8CA5", "confidence": "medium", "evidence": "explicit OOXML color"}
            ],
            "typography": {
                "display": {"value": "Reference Display", "confidence": "high", "evidence": "theme major font"},
                "title": {"value": "Reference Display", "confidence": "high", "evidence": "theme major font"},
                "body": {"value": "Reference Text", "confidence": "high", "evidence": "theme minor font"},
                "observed_families": ["Reference Display", "Reference Text"]
            },
            "backgrounds": {"dominant": "dark", "observed_colors": ["#101820"], "confidence": "high"},
            "whitespace": {"value": "high", "confidence": "medium", "evidence": "structural occupancy"},
            "visual_noise": {"value": "low", "confidence": "medium", "evidence": "object count"}
        },
        "layout_candidates": [
            {"id": "reference-layout-a", "geometry_signature": "abc123", "count": 4, "example_slides": [1, 2], "density_modes": ["low"], "media_frequency": 0.5, "chart_frequency": 0.25}
        ],
        "unresolved_fields": ["identity.logo_policy"],
        "guardrails": {"do_not_copy_content": True, "requires_brand_review": True, "reference_is_evidence_not_template": True},
        "confidence": "high"
    }


def _review():
    return {
        "schema_version": "0.1.0",
        "approve_reference_signals": True,
        "id": "reviewed_reference_v1",
        "family": "reviewed_reference",
        "identity": {
            "name": "Reviewed Reference",
            "logo_policy": {"usage": "minimal", "allowed_positions": ["bottom_right"]}
        },
        "tokens": {
            "typography": {
                "display": {"weight": 700},
                "title": {"weight": 600},
                "body": {"weight": 400},
                "caption": {"weight": 400}
            },
            "spacing": {"xs": 0.02, "sm": 0.035, "md": 0.06, "lg": 0.10},
            "radius": {"panel": 0.02},
            "shadow_policy": "minimal"
        },
        "visual_grammar": {
            "composition": {
                "symmetry": "low",
                "asymmetry": "high",
                "preferred_families": ["full_bleed", "center_stage", "dominant_visual", "asymmetric_split"],
                "discouraged_families": ["grid"]
            },
            "container": {"card_usage": "none", "preferred": ["open_regions", "full_bleed_media"], "discouraged": ["dashboard_panels"]},
            "hierarchy": {"headline_dominance": "very_high", "metric_scale": "hero"},
            "backgrounds": {"dominant": "dark", "dark_slide_roles": ["open", "claim", "evidence", "close"]}
        },
        "data_visualization": {
            "charts": {"palette_mode": "brand", "gridlines": "none", "legend": "direct_label", "three_d": False},
            "tables": {"vertical_rules": False, "zebra_rows": False, "header_style": "minimal"},
            "diagrams": {"line_weight": "light", "arrow_style": "clean", "semantic_color_usage": "medium"}
        },
        "imagery": {
            "photography": {"preferred": ["cinematic", "real_context"], "forbidden": ["generic_stock"]},
            "generated_images": {"allowed_roles": ["atmosphere", "hero_background"], "forbidden_roles": ["factual_chart", "source_evidence"]}
        },
        "iconography": {"usage": "low", "style": "minimal_outline", "stroke_weight": 1.25},
        "language": {"tone": ["confident", "minimal"], "title_style": "mixed", "max_title_chars_zh": 18, "preferred_terms": {}, "forbidden_terms": ["赋能"]}
    }


def validate_all():
    errors = []
    design = _design()

    no_review = build(design)
    if no_review["status"] != "review_required" or not no_review["missing_fields"]:
        errors.append(f"missing review must stay review_required: {no_review}")

    partial = {"schema_version": "0.1.0", "approve_reference_signals": True, "id": "partial_v1", "family": "partial"}
    partial_result = build(design, partial)
    if partial_result["status"] != "review_required" or "identity.logo_policy" not in partial_result["missing_fields"]:
        errors.append(f"partial review did not expose missing fields: {partial_result}")

    rejected_review = {"schema_version": "0.1.0", "approve_reference_signals": False, "id": "rejected_v1"}
    rejected = build(design, rejected_review)
    if rejected["status"] != "rejected" or rejected.get("candidate"):
        errors.append(f"explicit rejection must not produce candidate: {rejected}")

    full_review = _review()
    ready = build(design, full_review)
    if ready["status"] != "candidate_ready" or ready["review_required"]:
        errors.append(f"complete approved review should produce candidate: {ready}")
    else:
        candidate = ready["candidate"]
        if candidate["tokens"]["colors"].get("brand_primary") != "#2255AA":
            errors.append(f"reference primary color was not preserved: {candidate['tokens']['colors']}")
        if candidate["tokens"]["typography"]["title"]["family"] != "Reference Display":
            errors.append(f"reference title family was not inherited: {candidate['tokens']['typography']}")
        if candidate["tokens"]["typography"]["caption"]["family"] != "Reference Text":
            errors.append(f"caption should reuse approved reference body family when review supplies only weight: {candidate['tokens']['typography']}")
        if candidate["visual_grammar"]["whitespace"] != "high" or candidate["visual_grammar"]["visual_noise"] != "low":
            errors.append(f"reference whitespace/noise signals were not inherited: {candidate['visual_grammar']}")

    override = _review()
    override["tokens"]["color_overrides"] = {"brand_primary": "#CC2244"}
    override["tokens"]["typography"]["title"]["family"] = "Approved Title Override"
    override["visual_grammar"]["whitespace_override"] = "medium"
    overridden = build(design, override)
    if overridden["status"] != "candidate_ready":
        errors.append(f"override review should still produce candidate: {overridden}")
    else:
        candidate = overridden["candidate"]
        if candidate["tokens"]["colors"]["brand_primary"] != "#CC2244":
            errors.append("explicit brand color override did not win over reference signal")
        if candidate["tokens"]["typography"]["title"]["family"] != "Approved Title Override":
            errors.append("explicit font override did not win over reference signal")
        if candidate["visual_grammar"]["whitespace"] != "medium":
            errors.append("explicit whitespace override did not win over reference signal")
        if "colors.brand_primary" in overridden["accepted_reference_signals"]:
            errors.append("overridden reference color should not be reported as accepted signal")

    missing_color_design = copy.deepcopy(design)
    missing_color_design["brand_signals"]["colors"] = [
        signal for signal in missing_color_design["brand_signals"]["colors"] if signal["role"] != "text_primary"
    ]
    blocked = build(missing_color_design, _review())
    if blocked["status"] != "review_required" or "tokens.color_overrides.text_primary" not in blocked["missing_fields"]:
        errors.append(f"missing core color signal must require explicit override: {blocked}")

    return errors, {"cases": 6}


def main() -> int:
    errors, stats = validate_all()
    if errors:
        print(f"FAIL brand pack draft: {stats}")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"PASS brand pack draft: {stats}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
