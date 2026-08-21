#!/usr/bin/env python3
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path

from jsonschema import Draft202012Validator

from select_expressions import ROOT, load


def _schema_errors(value, schema_name: str):
    schema = load(ROOT / "schemas" / schema_name)
    return [error.message for error in Draft202012Validator(schema).iter_errors(value)]


def _overlap(a: dict, b: dict):
    return (
        a["x"] < b["x"] + b["w"]
        and a["x"] + a["w"] > b["x"]
        and a["y"] < b["y"] + b["h"]
        and a["y"] + a["h"] > b["y"]
    )


def _candidate_evidence(candidate: dict):
    return {
        "geometry_signature": candidate["geometry_signature"],
        "count": candidate["count"],
        "example_slides": list(candidate["example_slides"]),
        "observed_density_modes": list(candidate["density_modes"]),
    }


def _validate_archetype(archetype: dict, reference_candidate: dict, holdout_cases: list[dict]):
    errors = []
    wrapper = {
        "schema_version": "0.2.0",
        "catalog_version": "reference-candidate-validation",
        "archetypes": [archetype],
    }
    errors.extend("schema: " + message for message in _schema_errors(wrapper, "region-layout-catalog.schema.json"))
    if errors:
        return errors, 0

    regions = archetype["regions"]
    if "primary" not in regions:
        errors.append("archetype must include a primary region")
    if archetype["anchor"] not in regions:
        errors.append("anchor must reference an existing region")
    for name in archetype["reading_order"]:
        if name not in regions:
            errors.append(f"reading_order references unknown region={name}")
    for name, region in regions.items():
        if region["x"] + region["w"] > 1 + 1e-9 or region["y"] + region["h"] > 1 + 1e-9:
            errors.append(f"region={name} exceeds normalized slide canvas")
    if not archetype["constraints"]["collision_allowed"]:
        names = list(regions)
        for i, left in enumerate(names):
            for right in names[i + 1:]:
                if _overlap(regions[left], regions[right]):
                    errors.append(f"region overlap {left}<->{right}")

    compatibility = archetype.get("compatibility", {})
    expressions = set(compatibility.get("expression_families", []))
    roles = set(compatibility.get("roles", []))
    densities = set(compatibility.get("densities", []))
    if not expressions:
        errors.append("compatibility.expression_families must not be empty")
    if not roles:
        errors.append("compatibility.roles must not be empty")
    if not densities:
        errors.append("compatibility.densities must not be empty")

    observed_densities = set(reference_candidate.get("density_modes", []))
    if densities and observed_densities and not (densities & observed_densities):
        errors.append(
            "reviewed compatibility.densities has no overlap with observed reference density modes "
            f"observed={sorted(observed_densities)} reviewed={sorted(densities)}"
        )

    passed = 0
    unique_cases = set()
    for case in holdout_cases:
        signature = (case["role"], case["expression_family"], case["density"])
        unique_cases.add(signature)
        case_errors = []
        if case["role"] not in roles:
            case_errors.append(f"role={case['role']}")
        if case["expression_family"] not in expressions:
            case_errors.append(f"expression_family={case['expression_family']}")
        if case["density"] not in densities:
            case_errors.append(f"density={case['density']}")
        if case_errors:
            errors.append(f"holdout case={case['id']} outside declared compatibility: {', '.join(case_errors)}")
        else:
            passed += 1
    if len(unique_cases) < 3:
        errors.append("holdout cases must contain at least three distinct role/expression/density combinations")
    return errors, passed


def promote(design: dict, review: dict | None = None):
    design_errors = _schema_errors(design, "reference-design-profile.schema.json")
    if design_errors:
        raise ValueError("invalid reference design profile: " + "; ".join(design_errors))

    review = copy.deepcopy(review or {"schema_version": "0.1.0", "approve_layout_candidate": False})
    review_errors = _schema_errors(review, "reference-layout-review.schema.json")
    if review_errors:
        raise ValueError("invalid reference layout review: " + "; ".join(review_errors))

    candidate_id = review.get("candidate_id") or "unresolved"
    candidates = {candidate["id"]: candidate for candidate in design.get("layout_candidates", [])}
    candidate = candidates.get(candidate_id)
    if candidate is None:
        fallback = next(iter(candidates.values()), None)
        evidence = _candidate_evidence(fallback) if fallback else {
            "geometry_signature": "unknown",
            "count": 1,
            "example_slides": [1],
            "observed_density_modes": ["unknown"],
        }
    else:
        evidence = _candidate_evidence(candidate)

    base = {
        "schema_version": "0.1.0",
        "candidate_id": candidate_id,
        "missing_fields": [],
        "validation_errors": [],
        "evidence": evidence,
        "notes": [],
    }

    if review.get("approve_layout_candidate") is False and len(review) > 2:
        result = {
            **base,
            "status": "rejected",
            "notes": ["Reference layout candidate was explicitly rejected and was not promoted."],
        }
        wrapper_errors = _schema_errors(result, "layout-promotion-result.schema.json")
        if wrapper_errors:
            raise ValueError("invalid layout promotion result: " + "; ".join(wrapper_errors))
        return result

    required = ["candidate_id", "abstraction_statement", "semantic_regions_reviewed", "archetype", "holdout_cases"]
    missing = [name for name in required if name not in review]
    if not review.get("approve_layout_candidate"):
        missing.append("approve_layout_candidate=true")
    if review.get("semantic_regions_reviewed") is False:
        missing.append("semantic_regions_reviewed=true")

    validation_errors = []
    if candidate is None and "candidate_id" in review:
        validation_errors.append(f"candidate_id={candidate_id} does not exist in Reference Design Profile")

    archetype = review.get("archetype")
    holdout_cases = review.get("holdout_cases", [])
    passed = 0
    if not missing and candidate and archetype:
        production = load(ROOT / "catalog" / "region-layout-catalog.json")
        existing_ids = {item["id"] for item in production.get("archetypes", [])}
        if archetype.get("id") in existing_ids:
            validation_errors.append(f"archetype id={archetype.get('id')} already exists in production Region Layout Catalog")
        structural, passed = _validate_archetype(archetype, candidate, holdout_cases)
        validation_errors.extend(structural)

    if missing or validation_errors:
        result = {
            **base,
            "status": "review_required",
            "missing_fields": sorted(set(missing)),
            "validation_errors": validation_errors,
            "holdout_summary": {"cases": len(holdout_cases), "passed": passed},
            "notes": [
                "Reference geometry remains a staging candidate. Resolve review/validation issues before catalog eligibility."
            ],
        }
        wrapper_errors = _schema_errors(result, "layout-promotion-result.schema.json")
        if wrapper_errors:
            raise ValueError("invalid layout promotion result: " + "; ".join(wrapper_errors))
        return result

    result = {
        **base,
        "status": "eligible_for_catalog",
        "archetype": copy.deepcopy(archetype),
        "holdout_summary": {"cases": len(holdout_cases), "passed": passed},
        "notes": [
            "Candidate passed review, structural validation, production-id collision checks, observed-density consistency, and declared holdout compatibility. It is eligible for catalog merge but has not been inserted automatically."
        ],
    }
    wrapper_errors = _schema_errors(result, "layout-promotion-result.schema.json")
    if wrapper_errors:
        raise ValueError("invalid layout promotion result: " + "; ".join(wrapper_errors))
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("reference_design_profile")
    parser.add_argument("--review")
    parser.add_argument("-o", "--output")
    args = parser.parse_args()
    design = load(Path(args.reference_design_profile))
    review = load(Path(args.review)) if args.review else None
    result = promote(design, review)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
    else:
        print(text)
    return 0 if result["status"] == "eligible_for_catalog" else 2 if result["status"] == "review_required" else 3


if __name__ == "__main__":
    raise SystemExit(main())
