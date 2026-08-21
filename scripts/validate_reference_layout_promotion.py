#!/usr/bin/env python3
from __future__ import annotations

import copy

from promote_reference_layout import promote
from validate_brand_pack_draft import _design


def _review():
    return {
        "schema_version": "0.1.0",
        "approve_layout_candidate": True,
        "candidate_id": "reference-layout-a",
        "abstraction_statement": "A reusable evidence-first layout with a dominant proof area and a narrow explanatory rail, abstracted away from source content.",
        "semantic_regions_reviewed": True,
        "archetype": {
            "id": "reference-evidence-rail-v1",
            "family": "dominant_visual",
            "intent": "Use a dominant evidence region with a narrow explanation rail for proof-heavy slides.",
            "compatibility": {
                "expression_families": ["chart", "diagram"],
                "roles": ["evidence", "explain"],
                "densities": ["low", "medium"]
            },
            "regions": {
                "headline": {"kind": "headline", "x": 0.06, "y": 0.05, "w": 0.88, "h": 0.11, "z": 2, "required": False},
                "primary": {"kind": "primary", "x": 0.06, "y": 0.20, "w": 0.66, "h": 0.66, "z": 1, "required": True},
                "secondary": {"kind": "secondary", "x": 0.76, "y": 0.24, "w": 0.18, "h": 0.48, "z": 2, "required": False},
                "source": {"kind": "source", "x": 0.06, "y": 0.93, "w": 0.88, "h": 0.035, "z": 2, "required": False}
            },
            "reading_order": ["headline", "primary", "secondary", "source"],
            "anchor": "primary",
            "constraints": {"collision_allowed": False, "minimum_gap": 0.02, "overflow_strategy": "alternate_archetype_then_fail"}
        },
        "holdout_cases": [
            {"id": "case.chart.low", "role": "evidence", "expression_family": "chart", "density": "low"},
            {"id": "case.diagram.low", "role": "explain", "expression_family": "diagram", "density": "low"},
            {"id": "case.diagram.medium", "role": "evidence", "expression_family": "diagram", "density": "medium"}
        ]
    }


def validate_all():
    errors = []
    design = _design()

    missing = promote(design)
    if missing["status"] != "review_required" or not missing["missing_fields"]:
        errors.append(f"missing layout review must stay review_required: {missing}")

    rejected = promote(design, {"schema_version": "0.1.0", "approve_layout_candidate": False, "candidate_id": "reference-layout-a"})
    if rejected["status"] != "rejected" or rejected.get("archetype"):
        errors.append(f"explicit layout rejection must not promote candidate: {rejected}")

    unknown_review = _review()
    unknown_review["candidate_id"] = "reference-layout-missing"
    unknown = promote(design, unknown_review)
    if unknown["status"] != "review_required" or not any("does not exist" in item for item in unknown["validation_errors"]):
        errors.append(f"unknown reference candidate should be blocked: {unknown}")

    ready = promote(design, _review())
    if ready["status"] != "eligible_for_catalog" or ready["holdout_summary"] != {"cases": 3, "passed": 3}:
        errors.append(f"valid reviewed layout should become catalog-eligible: {ready}")

    collision = _review()
    collision["archetype"]["id"] = "dominant-visual-rail"
    collision_result = promote(design, collision)
    if collision_result["status"] != "review_required" or not any("already exists" in item for item in collision_result["validation_errors"]):
        errors.append(f"production catalog ID collision should block promotion: {collision_result}")

    overlap = _review()
    overlap["archetype"]["regions"]["secondary"] = {"kind": "secondary", "x": 0.60, "y": 0.30, "w": 0.30, "h": 0.40, "z": 2, "required": False}
    overlap_result = promote(design, overlap)
    if overlap_result["status"] != "review_required" or not any("overlap" in item for item in overlap_result["validation_errors"]):
        errors.append(f"overlapping reviewed regions should block promotion: {overlap_result}")

    bad_holdout = _review()
    bad_holdout["holdout_cases"][2] = {"id": "case.matrix.high", "role": "compare", "expression_family": "matrix", "density": "high"}
    bad_holdout_result = promote(design, bad_holdout)
    if bad_holdout_result["status"] != "review_required" or not any("holdout case" in item for item in bad_holdout_result["validation_errors"]):
        errors.append(f"holdout case outside compatibility should block promotion: {bad_holdout_result}")

    density_mismatch = _review()
    density_mismatch["archetype"]["compatibility"]["densities"] = ["high", "very_high"]
    density_mismatch["holdout_cases"] = [
        {"id": "case.chart.high", "role": "evidence", "expression_family": "chart", "density": "high"},
        {"id": "case.diagram.high", "role": "explain", "expression_family": "diagram", "density": "high"},
        {"id": "case.diagram.veryhigh", "role": "evidence", "expression_family": "diagram", "density": "very_high"}
    ]
    density_result = promote(design, density_mismatch)
    if density_result["status"] != "review_required" or not any("no overlap with observed" in item for item in density_result["validation_errors"]):
        errors.append(f"reviewed density with no observed support should block promotion: {density_result}")

    return errors, {"cases": 7}


def main() -> int:
    errors, stats = validate_all()
    if errors:
        print(f"FAIL reference layout promotion: {stats}")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"PASS reference layout promotion: {stats}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
