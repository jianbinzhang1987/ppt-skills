#!/usr/bin/env python3
from __future__ import annotations

from build_resolution_plan_v2 import build_fixture as build_resolution_plan
from compile_deck import compile_fixture
from resolution_results import validate_result
from run_resolution import run_fixture
from select_expressions import ROOT


def validate_all():
    errors = []
    fixture_dirs = sorted(
        p for p in (ROOT / "fixtures").iterdir()
        if p.is_dir() and (p / "deck-brief.json").exists()
    )
    total_requests = 0
    total_results = 0
    total_blocked = 0
    promoted_blocked = 0

    for fixture in fixture_dirs:
        requests, plan_diagnostics = build_resolution_plan(fixture)
        if plan_diagnostics:
            errors.append(f"{fixture.name}: plan diagnostics prevent runner validation")
            continue
        request_by_id = {request["id"]: request for request in requests}
        total_requests += len(requests)

        run = run_fixture(fixture)
        if run["diagnostics"]:
            errors.append(f"{fixture.name}: resolution runner returned diagnostics={run['diagnostics']}")
        if run["status"] != "resolution_required":
            errors.append(
                f"{fixture.name}: fixture placeholders/no mappings should remain resolution_required, got={run['status']}"
            )
        if len(run["results"]) != len(requests):
            errors.append(
                f"{fixture.name}: result count={len(run['results'])} request count={len(requests)}"
            )
        total_results += len(run["results"])

        seen_requests = set()
        for result in run["results"]:
            request_id = result.get("request_id")
            if request_id in seen_requests:
                errors.append(f"{fixture.name}: duplicate result for request={request_id}")
            seen_requests.add(request_id)
            request = request_by_id.get(request_id)
            if not request:
                errors.append(f"{fixture.name}: result references unknown request={request_id}")
                continue
            gate_errors = validate_result(request, result)
            if gate_errors:
                errors.append(
                    f"{fixture.name}/{request_id}: runner emitted result that fails Promotion Gate: {gate_errors}"
                )
            if result.get("status") != "blocked":
                errors.append(
                    f"{fixture.name}/{request_id}: synthetic fixture without mappings/source files unexpectedly resolved"
                )
            else:
                total_blocked += 1
        if seen_requests != set(request_by_id):
            errors.append(f"{fixture.name}: runner did not emit exactly one result per request")

        deck = compile_fixture(fixture, run["results"])
        if deck["build_status"] != "resolution_required":
            errors.append(
                f"{fixture.name}: blocked runner results should keep deck resolution_required, got={deck['build_status']}"
            )
        for slide in deck["slides"]:
            if slide["readiness"] == "contract_ready":
                if slide["promotion_status"] != "not_required":
                    errors.append(
                        f"{fixture.name}/{slide['slide_id']}: contract-ready slide promotion state changed"
                    )
            else:
                if slide["promotion_status"] != "blocked":
                    errors.append(
                        f"{fixture.name}/{slide['slide_id']}: supplied blocked result should produce blocked promotion state"
                    )
                else:
                    promoted_blocked += 1

    return errors, {
        "fixtures": len(fixture_dirs),
        "requests": total_requests,
        "results": total_results,
        "blocked_results": total_blocked,
        "blocked_promotions": promoted_blocked,
    }


def main() -> int:
    errors, stats = validate_all()
    if errors:
        print(f"FAIL resolution runner: {stats}")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"PASS resolution runner: {stats}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
