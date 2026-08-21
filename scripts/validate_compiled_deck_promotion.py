#!/usr/bin/env python3
from __future__ import annotations

import copy
from pathlib import Path

from build_resolution_plan_v2 import build_fixture as build_resolution_plan
from compile_deck import compile_fixture
from select_expressions import ROOT


def _lineage(source_refs):
    return [
        {
            "source_ref": source_ref,
            "method": "manual_verified",
            "notes": "Synthetic regression fixture only; this validates promotion state transitions, not real source extraction.",
        }
        for source_ref in source_refs
    ]


def _resolved_result(request):
    request_type = request["request_type"]
    source_refs = list(request.get("source_refs", []))
    proof_refs = list(request.get("proof_refs", []))
    payload = {}
    verification = {
        "source_refs_match": True,
        "no_invention": True,
        "source_semantics_preserved": True,
    }

    if request_type == "chart_series":
        payload = {
            "series": [
                {
                    "id": "test_series",
                    "label": "Synthetic regression series",
                    "points": [
                        {"x": "P1", "y": 1.0, "lower": 0.8, "upper": 1.2},
                        {"x": "P2", "y": 2.0, "lower": 1.7, "upper": 2.3},
                    ],
                }
            ]
        }
        verification["values_verified"] = True
        if request.get("fidelity", {}).get("required_uncertainty"):
            verification["uncertainty_preserved"] = True
    elif request_type == "metric_value":
        payload = {"value": 1.0, "unit": "test_unit"}
        verification["values_verified"] = True
    elif request_type == "document_content":
        fields = set(request.get("required_output", {}).get("fields", []))
        entries = []
        for source_ref in source_refs:
            if "source_summaries" in fields:
                entries.append(
                    {
                        "source_ref": source_ref,
                        "mode": "summary",
                        "text": f"Synthetic reviewed summary for {source_ref} used only to test promotion state.",
                        "locator": "synthetic-regression",
                    }
                )
            if "citations" in fields:
                entries.append(
                    {
                        "source_ref": source_ref,
                        "mode": "citation",
                        "locator": "synthetic-regression",
                    }
                )
        payload = {"entries": entries}
        verification["citations_verified"] = True
    elif request_type == "supporting_summary":
        evidence_ref = proof_refs[-1] if proof_refs else ""
        payload = {
            "items": [
                {
                    "text": "Synthetic reviewed supporting point used only to test promotion state.",
                    "evidence_refs": [evidence_ref],
                }
            ]
        }
    elif request_type == "asset_binding":
        source_ref = source_refs[0]
        if request.get("fidelity", {}).get("preserve_values") == "strict":
            verification["values_verified"] = True
        payload = {
            "source_ref": source_ref,
            "path": "/tmp/ppt-skills-synthetic-regression.png",
            "source_type": "image",
            "fingerprint": {"sha256": "a" * 64, "size_bytes": 1},
            "usage": "internal",
            "attribution_required": False,
        }
    else:
        raise ValueError(f"Unsupported test request type: {request_type}")

    return {
        "schema_version": "0.1.0",
        "id": f"result.test.{request['deck_id']}.{request['slide_id']}.{request_type}",
        "request_id": request["id"],
        "deck_id": request["deck_id"],
        "slide_id": request["slide_id"],
        "resolver": request["resolver"],
        "request_type": request_type,
        "status": "resolved",
        "source_refs": source_refs,
        "proof_refs": proof_refs,
        "payload": payload,
        "lineage": (
            [
                {
                    "source_ref": source_refs[0],
                    "method": "file_reference",
                    "notes": "Synthetic regression asset used only to test promotion state transitions.",
                }
            ]
            if request_type == "asset_binding"
            else _lineage(source_refs)
        ),
        "verification": verification,
    }


def _blocked_result(request):
    return {
        "schema_version": "0.1.0",
        "id": f"result.blocked.{request['deck_id']}.{request['slide_id']}",
        "request_id": request["id"],
        "deck_id": request["deck_id"],
        "slide_id": request["slide_id"],
        "resolver": request["resolver"],
        "request_type": request["request_type"],
        "status": "blocked",
        "source_refs": list(request.get("source_refs", [])),
        "proof_refs": list(request.get("proof_refs", [])),
        "verification": {
            "source_refs_match": True,
            "no_invention": True,
            "source_semantics_preserved": True,
        },
        "blockers": [
            {
                "code": "MANUAL_REVIEW_REQUIRED",
                "message": "Synthetic blocked result for promotion-state regression.",
            }
        ],
    }


def validate_all():
    errors = []
    fixture_dirs = sorted(
        p for p in (ROOT / "fixtures").iterdir()
        if p.is_dir() and (p / "deck-brief.json").exists()
    )
    render_ready = 0
    blocked_cases = 0
    invalid_cases = 0

    for fixture in fixture_dirs:
        requests, diagnostics = build_resolution_plan(fixture)
        if diagnostics:
            errors.append(f"{fixture.name}: resolution plan diagnostics prevent promotion test")
            continue
        results = [_resolved_result(request) for request in requests]

        deck = compile_fixture(fixture, results)
        if deck["build_status"] != "render_ready":
            errors.append(
                f"{fixture.name}: all verified synthetic results should promote deck to render_ready, got={deck['build_status']} diagnostics={deck['diagnostics']}"
            )
        elif any(
            slide["promotion_status"] not in {"not_required", "verified"}
            for slide in deck["slides"]
        ):
            errors.append(f"{fixture.name}: render_ready deck contains non-promoted slide")
        else:
            render_ready += 1

        if requests:
            blocked_results = copy.deepcopy(results)
            blocked_results[0] = _blocked_result(requests[0])
            deck = compile_fixture(fixture, blocked_results)
            blocked_slide = requests[0]["slide_id"]
            statuses = {
                slide["slide_id"]: slide["promotion_status"] for slide in deck["slides"]
            }
            if deck["build_status"] != "resolution_required" or statuses.get(blocked_slide) != "blocked":
                errors.append(
                    f"{fixture.name}: blocked result should keep deck resolution_required and slide blocked; got deck={deck['build_status']} slide={statuses.get(blocked_slide)}"
                )
            else:
                blocked_cases += 1

            invalid_results = copy.deepcopy(results)
            invalid_results[0]["source_refs"] = ["src.outside.request"]
            deck = compile_fixture(fixture, invalid_results)
            if deck["build_status"] != "failed":
                errors.append(
                    f"{fixture.name}: invalid result lineage should fail compiled deck, got={deck['build_status']}"
                )
            else:
                invalid_cases += 1

    return errors, {
        "fixtures": len(fixture_dirs),
        "render_ready": render_ready,
        "blocked_cases": blocked_cases,
        "invalid_cases": invalid_cases,
    }


def main() -> int:
    errors, stats = validate_all()
    if errors:
        print(f"FAIL compiled deck promotion transitions: {stats}")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"PASS compiled deck promotion transitions: {stats}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
