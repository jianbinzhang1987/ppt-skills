#!/usr/bin/env python3
from __future__ import annotations

import copy
import json
import tempfile
from pathlib import Path

import visual_critic as vc
from select_expressions import ROOT
from visual_repair_planner import build_plan


def _deck():
    return {
        "deck_id": "critic_test_001",
        "slides": [
            {"slide_id": "s01", "order": 1, "role": "open", "claim": {"text": "Opening claim"}, "expression": {"family": "statement", "composition_family": "full_bleed"}},
            {"slide_id": "s02", "order": 2, "role": "evidence", "claim": {"text": "Evidence claim"}, "expression": {"family": "chart", "composition_family": "dominant_visual"}},
            {"slide_id": "s03", "order": 3, "role": "explain", "claim": {"text": "Mechanism claim"}, "expression": {"family": "diagram", "composition_family": "split"}},
            {"slide_id": "s04", "order": 4, "role": "compare", "claim": {"text": "Comparison claim"}, "expression": {"family": "matrix", "composition_family": "matrix"}}
        ]
    }


def _slide(index, composition, activity=0.18, luminance=0.06, balance=0.18, similarity=None, primary=0.18):
    return {
        "slide": index,
        "image_size": [1600, 900],
        "stddev": 35.0,
        "dynamic_range": 220,
        "edge_activity": 0.04,
        "page_activity": activity,
        "visual_balance": balance,
        "background_rgb": [8, 11, 16],
        "background_luminance": luminance,
        "region_activity": {
            "headline": {"activity": 0.08, "balance": 0.0},
            "primary": {"activity": primary, "balance": balance}
        },
        "adjacent_similarity": similarity,
        "composition": composition
    }


def _good_render():
    return {
        "status": "pass",
        "environment": {"missing": []},
        "errors": [],
        "warnings": [],
        "slides": [
            _slide(1, "full_bleed", activity=0.15),
            _slide(2, "dominant_visual", similarity=0.45),
            _slide(3, "split", balance=0.2, similarity=0.5),
            _slide(4, "matrix", balance=0.1, similarity=0.55)
        ]
    }


def validate_all():
    errors = []
    brand_path = ROOT / "fixtures" / "product-launch" / "brand-pack.json"
    with tempfile.TemporaryDirectory(prefix="ppt-skills-critic-test-") as tmp:
        root = Path(tmp)
        deck_path = root / "deck.json"
        deck_path.write_text(json.dumps(_deck(), ensure_ascii=False, indent=2), encoding="utf-8")
        dummy = root / "dummy.pptx"
        dummy.write_bytes(b"test")

        original = vc.qa_pptx
        try:
            vc.qa_pptx = lambda *_args, **_kwargs: _good_render()
            good = vc.critique(dummy, deck_path, brand_path)
            if good["status"] != "pass" or good["diagnostics"]:
                errors.append(f"good render should pass without diagnostics: {good}")
            plan = build_plan(good)
            if plan["status"] != "no_repair_needed" or plan["actions"]:
                errors.append(f"good critic report should need no repair: {plan}")

            bad_render = _good_render()
            bad_render["slides"][1]["background_luminance"] = 0.92
            bad_render["slides"][1]["page_activity"] = 0.72
            bad_render["slides"][2]["region_activity"]["primary"]["activity"] = 0.001
            bad_render["slides"][3]["adjacent_similarity"] = 0.991
            vc.qa_pptx = lambda *_args, **_kwargs: bad_render
            bad = vc.critique(dummy, deck_path, brand_path)
            codes = {d["code"] for d in bad["diagnostics"]}
            expected = {"BRAND_CONFLICT", "DENSITY_CONFLICT", "REGION_EMPTY", "DECK_REPETITION"}
            if bad["status"] != "repair_required" or not expected.issubset(codes):
                errors.append(f"bad render did not produce expected critic diagnostics: status={bad['status']} codes={sorted(codes)}")
            plan = build_plan(bad, iteration=1, max_iterations=3)
            if plan["status"] != "repair_required" or not plan["actions"]:
                errors.append(f"repairable critic report should create actions: {plan}")
            sources = {a["source_of_truth"] for a in plan["actions"]}
            if not {"brand_pack", "region_layout", "expression_contract", "deck_rhythm"}.issubset(sources):
                errors.append(f"repair plan lost owner/source-of-truth routing: {sorted(sources)}")
            terminal = build_plan(bad, iteration=3, max_iterations=3)
            if terminal["status"] != "manual_review":
                errors.append(f"max iteration must escalate to manual_review: {terminal['status']}")

            failed_render = {"status": "failed", "environment": {"missing": []}, "errors": ["office conversion failed"], "warnings": [], "slides": []}
            vc.qa_pptx = lambda *_args, **_kwargs: failed_render
            failed = vc.critique(dummy, deck_path, brand_path)
            if failed["status"] != "failed" or "RENDER_OVERFLOW" not in {d["code"] for d in failed["diagnostics"]}:
                errors.append(f"render failure must become hard critic failure: {failed}")

            blocked_render = {"status": "environment_blocked", "environment": {"missing": ["libreoffice"]}, "errors": [], "warnings": [], "slides": []}
            vc.qa_pptx = lambda *_args, **_kwargs: blocked_render
            blocked = vc.critique(dummy, deck_path, brand_path)
            if blocked["status"] != "environment_blocked":
                errors.append(f"environment block must remain explicit: {blocked}")
            blocked_plan = build_plan(blocked)
            if blocked_plan["status"] != "environment_blocked" or blocked_plan["actions"]:
                errors.append(f"environment-blocked critic must not invent repair actions: {blocked_plan}")
        finally:
            vc.qa_pptx = original

    return errors, {"cases": 6}


def main() -> int:
    errors, stats = validate_all()
    if errors:
        print(f"FAIL visual critic: {stats}")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"PASS visual critic: {stats}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
