#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from jsonschema import Draft202012Validator

from build_resolution_plan_v2 import build_fixture as build_resolution_plan
from compile_region_layouts import compile_fixture as compile_regions
from estimate_content_budget import estimate_fixture
from render_readiness import COMPILERS, readiness_for_fixture
from project_design import require_project_brand
from resolution_results import validate_result
from select_expressions import ROOT, load, select_fixture


def _diag(code: str, message: str, *, severity: str = "error", owner: str = "qa", details=None):
    result = {"code": code, "severity": severity, "owner": owner, "message": message}
    if details:
        result["details"] = details
    return result


def _index_results(requests: list[dict], results: list[dict], diagnostics: list[dict]):
    requests_by_id = {request["id"]: request for request in requests}
    results_by_request: dict[str, dict] = {}
    invalid_requests: set[str] = set()

    for result in results:
        request_id = result.get("request_id")
        if not request_id:
            diagnostics.append(_diag(
                "INVALID_REFERENCE",
                "Resolution result is missing request_id.",
                details={"result_id": result.get("id")},
            ))
            continue
        if request_id in results_by_request:
            diagnostics.append(_diag(
                "INVALID_REFERENCE",
                f"Multiple resolution results target request={request_id}.",
                details={"request_id": request_id},
            ))
            invalid_requests.add(request_id)
            continue
        request = requests_by_id.get(request_id)
        if not request:
            diagnostics.append(_diag(
                "INVALID_REFERENCE",
                f"Resolution result targets unknown request={request_id}.",
                details={"request_id": request_id, "result_id": result.get("id")},
            ))
            continue

        errors = validate_result(request, result)
        if errors:
            diagnostics.append(_diag(
                "SOURCE_FIDELITY_CONFLICT",
                f"Resolution result failed promotion validation for request={request_id}.",
                details={"request_id": request_id, "result_id": result.get("id"), "errors": errors},
            ))
            invalid_requests.add(request_id)
        results_by_request[request_id] = result

    return results_by_request, invalid_requests


def compile_fixture(fixture: Path, resolution_results: list[dict] | None = None):
    deck = load(fixture / "deck-brief.json")
    brand = require_project_brand(fixture)
    slides = sorted(load(fixture / "slides.json"), key=lambda x: x["order"])
    selections = {x["slide_id"]: x for x in select_fixture(fixture)}

    region_contracts, region_diags = compile_regions(fixture)
    regions = {x["slide_id"]: x for x in region_contracts}

    readiness_rows, readiness_diags = readiness_for_fixture(fixture)
    readiness = {x["slide_id"]: x for x in readiness_rows}

    budget_reports, budget_errors = estimate_fixture(fixture)
    budgets = {x["slide_id"]: x for x in budget_reports}

    resolution_requests, resolution_diags = build_resolution_plan(fixture)
    requests_by_slide: dict[str, list[dict]] = {}
    for request in resolution_requests:
        requests_by_slide.setdefault(request["slide_id"], []).append(request)

    supplied_results = resolution_results or []
    diagnostics: list[dict] = []
    diagnostics.extend(region_diags)
    diagnostics.extend(d for _, d in readiness_diags)
    diagnostics.extend(resolution_diags)
    if budget_errors:
        diagnostics.extend(
            _diag("CONTENT_OVER_BUDGET", error, owner="qa") for error in budget_errors
        )

    results_by_request, invalid_result_requests = _index_results(
        resolution_requests, supplied_results, diagnostics
    )

    internal: dict[str, dict] = {}
    for compiler_name, compiler in COMPILERS.items():
        contracts, compiler_diags = compiler(fixture)
        diagnostics.extend(compiler_diags)
        for contract in contracts:
            sid = contract["slide_id"]
            if sid in internal:
                diagnostics.append(_diag(
                    "INVALID_REFERENCE",
                    f"Multiple internal compilers claimed slide={sid}: "
                    f"{internal[sid]['compiler']}, {compiler_name}.",
                ))
                continue
            internal[sid] = {"compiler": compiler_name, "contract": contract}

    built = []
    for slide in slides:
        sid = slide["id"]
        selection = selections[sid]
        rr = readiness[sid]
        if "diagnostic" in selection or sid not in regions or sid not in internal:
            continue

        slide_requests = requests_by_slide.get(sid, [])
        request_ids = [request["id"] for request in slide_requests]
        result_ids = []

        if rr["status"] == "contract_ready":
            promotion_status = "not_required"
            if slide_requests:
                diagnostics.append(_diag(
                    "INVALID_REFERENCE",
                    f"Slide={sid} is contract_ready but still has resolution requests.",
                    details={"request_ids": request_ids},
                ))
        else:
            if not slide_requests:
                promotion_status = "blocked"
                diagnostics.append(_diag(
                    "INVALID_REFERENCE",
                    f"Unresolved slide={sid} has no resolution request.",
                    details={"readiness": rr["status"]},
                ))
            else:
                states = []
                for request in slide_requests:
                    request_id = request["id"]
                    result = results_by_request.get(request_id)
                    if result:
                        result_ids.append(result.get("id", request_id))
                    if request_id in invalid_result_requests:
                        states.append("blocked")
                    elif not result:
                        states.append("pending")
                    elif result.get("status") == "blocked":
                        states.append("blocked")
                    elif result.get("status") == "resolved":
                        states.append("verified")
                    else:
                        states.append("blocked")

                if states and all(state == "verified" for state in states):
                    promotion_status = "verified"
                elif "blocked" in states:
                    promotion_status = "blocked"
                else:
                    promotion_status = "pending"

        built.append({
            "slide_id": sid,
            "order": slide["order"],
            "role": slide["role"],
            "claim": slide.get("claim"),
            "expression": {
                "id": selection["expression_id"],
                "family": selection["expression_family"],
                "composition_family": selection["composition_family"],
                "composition_variant": selection["composition_variant"],
                "estimated_density": selection["estimated_density"],
            },
            "readiness": rr["status"],
            "promotion_status": promotion_status,
            "region_layout": regions[sid],
            "internal_contract": internal[sid],
            "content_budget": budgets[sid],
            "resolution_request_ids": request_ids,
            "resolution_result_ids": result_ids,
        })

    has_error = any(
        isinstance(diagnostic, dict) and diagnostic.get("severity") in {"error", "fatal"}
        for diagnostic in diagnostics
    )
    promoted = all(
        slide["promotion_status"] in {"not_required", "verified"} for slide in built
    )
    if has_error or len(built) != len(slides):
        status = "failed"
    elif promoted:
        status = "render_ready"
    else:
        status = "resolution_required"

    result = {
        "schema_version": "0.1.0",
        "deck_id": deck["deck_id"],
        "brand_pack_ref": brand["id"],
        "build_status": status,
        "slides": built,
        "resolution_requests": resolution_requests,
        "resolution_results": supplied_results,
        "diagnostics": diagnostics,
    }

    validator = Draft202012Validator(load(ROOT / "schemas" / "compiled-deck.schema.json"))
    schema_errors = [error.message for error in validator.iter_errors(result)]
    if schema_errors:
        result["build_status"] = "failed"
        result["diagnostics"].extend(
            _diag("INVALID_REFERENCE", "compiled deck schema: " + error, owner="qa")
            for error in schema_errors
        )
    return result


def _load_results(path: Path | None) -> list[dict]:
    if path is None:
        return []
    payload = load(path)
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict) and isinstance(payload.get("results"), list):
        return payload["results"]
    raise ValueError("Resolution results file must be a JSON array or an object with results[].")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("fixture", nargs="?", default="fixtures/ceo-strategy")
    parser.add_argument("--results")
    args = parser.parse_args()

    fixture = Path(args.fixture)
    if not fixture.is_absolute():
        fixture = ROOT / fixture
    result_path = Path(args.results) if args.results else None
    if result_path and not result_path.is_absolute():
        result_path = ROOT / result_path

    result = compile_fixture(fixture, _load_results(result_path))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result["build_status"] == "failed" else 0


if __name__ == "__main__":
    raise SystemExit(main())
