#!/usr/bin/env python3
from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path

from analyze_reference_deck import analyze
from build_brand_pack_draft import build as build_brand_pack_draft
from build_resolution_plan_v2 import build_fixture as build_resolution_plan
from compile_deck import compile_fixture
from derive_reference_design_profile import derive
from select_expressions import ROOT, load
from validate_compiled_deck_promotion import _resolved_result
from validate_native_pptx_all import _materialize_asset_result


def _review_from_brand(brand: dict):
    typography = brand["tokens"]["typography"]
    return {
        "schema_version": "0.1.0",
        "approve_reference_signals": True,
        "id": "roundtrip_reference_brand_v1",
        "family": "roundtrip_reference_brand",
        "identity": brand.get("identity", {"name": "Roundtrip Reference", "logo_policy": {"usage": "none", "allowed_positions": []}}),
        "tokens": {
            "typography": {
                role: {"weight": typography[role]["weight"]}
                for role in ("display", "title", "body", "caption")
                if role in typography
            },
            "spacing": brand["tokens"]["spacing"],
            "radius": brand["tokens"].get("radius", {}),
            "shadow_policy": brand["tokens"].get("shadow_policy", "none")
        },
        "visual_grammar": {
            "composition": brand["visual_grammar"]["composition"],
            "container": brand["visual_grammar"]["container"],
            "hierarchy": brand["visual_grammar"]["hierarchy"],
            "backgrounds": brand["visual_grammar"]["backgrounds"],
            "whitespace_override": brand["visual_grammar"]["whitespace"],
            **({"visual_noise_override": brand["visual_grammar"]["visual_noise"]} if brand["visual_grammar"].get("visual_noise") else {})
        },
        "data_visualization": brand["data_visualization"],
        "imagery": brand["imagery"],
        "iconography": brand.get("iconography", {"usage": "none", "style": "none", "stroke_weight": 0}),
        "language": brand["language"]
    }


def validate_all():
    errors = []
    fixture = ROOT / "fixtures" / "product-launch"
    requests, diagnostics = build_resolution_plan(fixture)
    if diagnostics:
        return [f"resolution plan diagnostics={diagnostics}"], {"slides": 0}

    with tempfile.TemporaryDirectory(prefix="ppt-skills-reference-profile-") as tmp:
        root = Path(tmp)
        results = []
        asset_index = 0
        for request in requests:
            result = _resolved_result(request)
            if request["request_type"] == "asset_binding":
                asset_index += 1
                result = _materialize_asset_result(result, root, asset_index)
            results.append(result)

        deck = compile_fixture(fixture, results)
        if deck["build_status"] != "render_ready":
            return [f"test deck did not promote: {deck['diagnostics']}"], {"slides": 0}

        compiled = root / "compiled.json"
        output = root / "reference.pptx"
        compiled.write_text(json.dumps(deck, ensure_ascii=False, indent=2), encoding="utf-8")
        proc = subprocess.run(
            [
                "node",
                str(ROOT / "scripts" / "render_pptx.js"),
                str(compiled),
                str(fixture / "brand-pack.json"),
                str(output),
            ],
            capture_output=True,
            text=True,
            timeout=90,
        )
        if proc.returncode != 0 or not output.exists():
            return ["native reference sample failed: " + (proc.stderr.strip() or proc.stdout.strip())], {"slides": 0}

        profile = analyze(output)
        if profile["package"]["slides"] != 10:
            errors.append(f"expected 10 slides, got={profile['package']['slides']}")
        if profile["package"]["charts"] < 1:
            errors.append(f"expected at least one chart package part, got={profile['package']['charts']}")
        if profile["package"]["media"] < 1:
            errors.append(f"expected media package parts, got={profile['package']['media']}")
        if profile["package"]["layouts"] < 1 or profile["package"]["masters"] < 1:
            errors.append(f"master/layout analysis missing: {profile['package']}")
        if profile["confidence"]["layout"] != "high":
            errors.append(f"native deck layout relationships should resolve with high confidence: {profile['confidence']}")
        if not profile["observed"]["geometry_signatures"] or profile["rhythm"]["geometry_diversity"] <= 0.2:
            errors.append(f"geometry diversity was not extracted: {profile['rhythm']}")
        if not profile["observed"]["font_sizes"]:
            errors.append("explicit font sizes were not extracted")
        if not profile["theme"].get("colors"):
            errors.append(f"theme colors were not extracted: {profile['theme']}")
        if len(profile["slides"]) != 10 or any(slide["layout"] == "unknown" for slide in profile["slides"]):
            errors.append("per-slide layout binding was not preserved")
        target_kinds = set()
        for slide in profile["slides"]:
            targets = slide.get("editable_targets", [])
            if not targets:
                errors.append(f"slide={slide['order']}: no editable OOXML targets were extracted")
                continue
            shape_ids = [target["shape_id"] for target in targets]
            if len(shape_ids) != len(set(shape_ids)):
                errors.append(f"slide={slide['order']}: editable target shape_id values are not unique")
            target_kinds.update(target["kind"] for target in targets)
        expected_target_kinds = {"text_shape", "picture", "chart"}
        if not expected_target_kinds.issubset(target_kinds):
            errors.append(
                f"editable target extraction missing expected kinds={sorted(expected_target_kinds - target_kinds)} observed={sorted(target_kinds)}"
            )

        design = derive(profile)
        if design["brand_signals"]["backgrounds"]["dominant"] != "dark":
            errors.append(f"expected dark reference background signal, got={design['brand_signals']['backgrounds']}")
        if not design["brand_signals"]["colors"]:
            errors.append("reference design profile produced no color signals")
        if not design["brand_signals"]["typography"].get("title") or not design["brand_signals"]["typography"].get("body"):
            errors.append(f"reference design profile lost typography signals: {design['brand_signals']['typography']}")
        if len(design["layout_candidates"]) < 3:
            errors.append(f"expected multiple geometry-derived layout candidates, got={len(design['layout_candidates'])}")
        if design["status"] != "usable_with_review" or not design["unresolved_fields"]:
            errors.append(f"reference design profile should be usable with explicit unresolved fields: {design['status']} {design['unresolved_fields']}")

        brand = load(fixture / "brand-pack.json")
        brand_result = build_brand_pack_draft(design, _review_from_brand(brand))
        if brand_result["status"] != "candidate_ready":
            errors.append(f"reviewed reference design did not produce Brand Pack candidate: {brand_result}")
        elif brand_result["candidate"]["visual_grammar"]["whitespace"] != brand["visual_grammar"]["whitespace"]:
            errors.append("explicit Brand Review whitespace override did not win during round-trip")

        return errors, {
            "slides": profile["package"]["slides"],
            "charts": profile["package"]["charts"],
            "media": profile["package"]["media"],
            "layouts": profile["package"]["layouts"],
            "geometry_diversity": profile["rhythm"]["geometry_diversity"],
            "theme_confidence": profile["confidence"]["theme"],
            "design_confidence": design["confidence"],
            "layout_candidates": len(design["layout_candidates"]),
            "brand_candidate": brand_result["status"],
            "editable_target_kinds": sorted(target_kinds),
        }


def main() -> int:
    errors, stats = validate_all()
    if errors:
        print(f"FAIL reference deck analyzer: {stats}")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"PASS reference deck analyzer: {stats}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
