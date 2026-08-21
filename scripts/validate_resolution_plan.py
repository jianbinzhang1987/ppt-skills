#!/usr/bin/env python3
from __future__ import annotations

from collections import Counter

from build_resolution_plan_v2 import build_fixture as build_resolution_plan
from compile_assets import compile_fixture as compile_assets
from render_readiness import readiness_for_fixture
from select_expressions import ROOT


EXPECTED_TYPES = {
    "chart_series": 10,
    "metric_value": 1,
    "document_content": 2,
    "supporting_summary": 1,
    "asset_binding": 4,
}


def validate_all():
    errors = []
    fixture_dirs = sorted(
        p for p in (ROOT / "fixtures").iterdir()
        if p.is_dir() and (p / "deck-brief.json").exists()
    )
    type_counts = Counter()
    resolver_counts = Counter()
    total = 0

    for fixture in fixture_dirs:
        requests, diagnostics = build_resolution_plan(fixture)
        if diagnostics:
            errors.append(f"{fixture.name}: resolution plan diagnostics={diagnostics}")
            continue

        readiness_rows, readiness_diags = readiness_for_fixture(fixture)
        if readiness_diags:
            errors.append(f"{fixture.name}: readiness diagnostics prevent plan validation")
            continue
        unresolved = {
            row["slide_id"]: row
            for row in readiness_rows
            if row["status"] != "contract_ready"
        }
        requests_by_slide = {}
        for request in requests:
            total += 1
            type_counts[request["request_type"]] += 1
            resolver_counts[request["resolver"]] += 1
            sid = request["slide_id"]
            if sid in requests_by_slide:
                errors.append(f"{fixture.name}: multiple resolution requests for slide={sid}")
            requests_by_slide[sid] = request
            if request["status"] != "pending":
                errors.append(f"{fixture.name}/{sid}: generated request must start pending")
            if request["resolver"] == "data" and request["request_type"] not in {"chart_series", "metric_value"}:
                errors.append(f"{fixture.name}/{sid}: invalid data request type={request['request_type']}")
            if request["resolver"] == "document" and request["request_type"] != "document_content":
                errors.append(f"{fixture.name}/{sid}: invalid document request type")
            if request["resolver"] == "content" and request["request_type"] != "supporting_summary":
                errors.append(f"{fixture.name}/{sid}: invalid content request type")
            if request["resolver"] == "asset" and request["request_type"] != "asset_binding":
                errors.append(f"{fixture.name}/{sid}: invalid asset request type")

        if set(requests_by_slide) != set(unresolved):
            errors.append(
                f"{fixture.name}: resolution request slide set must equal unresolved slide set; "
                f"requests={sorted(requests_by_slide)} unresolved={sorted(unresolved)}"
            )

        asset_contracts, asset_diags = compile_assets(fixture)
        if asset_diags:
            errors.append(f"{fixture.name}: asset compiler diagnostics prevent plan validation")
        asset_by_slide = {contract["slide_id"]: contract for contract in asset_contracts}
        for sid, contract in asset_by_slide.items():
            row = unresolved.get(sid)
            request = requests_by_slide.get(sid)
            if not row:
                errors.append(f"{fixture.name}/{sid}: registry-only asset did not become unresolved")
                continue
            if row["status"] != "source_resolution_required":
                errors.append(
                    f"{fixture.name}/{sid}: registry-only asset should require source resolution, got={row['status']}"
                )
            if not request or request["request_type"] != "asset_binding" or request["resolver"] != "asset":
                errors.append(f"{fixture.name}/{sid}: asset slide missing asset_binding request")
                continue
            expected_source = contract["asset_binding"]["source_ref"]
            if request["source_refs"] != [expected_source]:
                errors.append(
                    f"{fixture.name}/{sid}: asset request source mismatch expected={expected_source} actual={request['source_refs']}"
                )
            if contract["asset_binding"]["status"] != "registry_only":
                errors.append(f"{fixture.name}/{sid}: compile-time asset binding must remain registry_only")

    if total != sum(EXPECTED_TYPES.values()):
        errors.append(f"corpus: expected {sum(EXPECTED_TYPES.values())} requests, got={total}")
    if dict(type_counts) != EXPECTED_TYPES:
        errors.append(f"corpus: request type counts mismatch expected={EXPECTED_TYPES} actual={dict(type_counts)}")
    expected_resolvers = {"data": 11, "document": 2, "content": 1, "asset": 4}
    if dict(resolver_counts) != expected_resolvers:
        errors.append(
            f"corpus: resolver counts mismatch expected={expected_resolvers} actual={dict(resolver_counts)}"
        )

    return errors, {
        "fixtures": len(fixture_dirs),
        "requests": total,
        "request_types": dict(type_counts),
        "resolvers": dict(resolver_counts),
    }


def main() -> int:
    errors, stats = validate_all()
    if errors:
        print(f"FAIL resolution plan: {stats}")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"PASS resolution plan: {stats}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
