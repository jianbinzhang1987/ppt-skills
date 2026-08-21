#!/usr/bin/env python3
from __future__ import annotations

import tempfile
from pathlib import Path

from openpyxl import Workbook

from data_resolver import resolve_request
from resolution_results import validate_result
from source_resolver import resolve_source


def _source(path: str):
    return {
        "id": "src.data",
        "type": "workbook",
        "title": "Resolver Test Workbook",
        "origin": {"path": path},
        "locator": {"sheet": "Data", "range": "A1:F5"},
        "trust": {"level": "authoritative", "verified": True},
        "rights": {"usage": "internal", "attribution_required": False},
    }


def _request(slide_id: str, request_type: str, *, uncertainty=False):
    return {
        "schema_version": "0.1.0",
        "id": f"resolve.test.{slide_id}.{request_type}",
        "deck_id": "resolver_test",
        "slide_id": slide_id,
        "resolver": "data",
        "request_type": request_type,
        "source_refs": ["src.data"],
        "proof_refs": [f"proof.{slide_id}"],
        "required_output": {"fields": ["series"] if request_type == "chart_series" else ["value"]},
        "fidelity": {
            "allow_invention": False,
            "preserve_source_semantics": True,
            "preserve_values": "strict",
            **({"required_uncertainty": True} if uncertainty else {}),
        },
        "status": "pending",
    }


def _metric_mapping(request, snapshot, cell="B2"):
    return {
        "schema_version": "0.1.0",
        "id": f"mapping.{request['slide_id']}",
        "request_id": request["id"],
        "source_ref": "src.data",
        "snapshot_id": snapshot["id"],
        "snapshot_sha256": snapshot["fingerprint"]["sha256"],
        "mapping_type": "metric_cell",
        "metric": {"value_cell": cell, "unit": "ms", "label": "Latency"},
    }


def _chart_mapping(request, snapshot, *, bounds=False):
    series = {
        "id": "actual",
        "label": "Actual",
        "value_column": "B",
    }
    if bounds:
        series["lower_column"] = "C"
        series["upper_column"] = "D"
    return {
        "schema_version": "0.1.0",
        "id": f"mapping.{request['slide_id']}",
        "request_id": request["id"],
        "source_ref": "src.data",
        "snapshot_id": snapshot["id"],
        "snapshot_sha256": snapshot["fingerprint"]["sha256"],
        "mapping_type": "chart_table",
        "chart": {
            "data_start_row": 2,
            "data_end_row": 4,
            "category_column": "A",
            "series": [series],
        },
    }


def validate_all():
    errors = []
    passed = 0
    total = 6

    with tempfile.TemporaryDirectory(prefix="ppt-skills-data-") as tmp:
        root = Path(tmp)
        fixture = root / "fixture"
        fixture.mkdir()
        workbook_path = root / "data.xlsx"

        wb = Workbook()
        ws = wb.active
        ws.title = "Data"
        ws.append(["Period", "Actual", "Lower", "Upper", "Metric", "Formula"])
        ws.append(["Q1", 10, 8, 12, 42.5, "=E2*2"])
        ws.append(["Q2", 13, 11, 15, None, None])
        ws.append(["Q3", 17, 14, 20, None, None])
        ws.append(["Q4", "not-a-number", 15, 21, None, None])
        wb.save(workbook_path)

        snapshot = resolve_source(fixture, _source("data.xlsx"), root)
        if snapshot.get("status") != "resolved":
            return ["test source snapshot did not resolve"], {"passed": 0, "total": total}

        # 1. Explicit numeric metric resolves and passes Promotion Gate.
        request = _request("s01", "metric_value")
        mapping = _metric_mapping(request, snapshot, "E2")
        result = resolve_request(request, mapping, snapshot)
        if result.get("status") != "resolved" or result.get("payload", {}).get("value") != 42.5 or validate_result(request, result):
            errors.append(f"valid metric mapping failed: {result}")
        else:
            passed += 1

        # 2. Formula without cached value is blocked rather than evaluated/invented.
        request = _request("s02", "metric_value")
        mapping = _metric_mapping(request, snapshot, "F2")
        result = resolve_request(request, mapping, snapshot)
        if result.get("status") != "blocked" or result.get("blockers", [{}])[0].get("code") != "AMBIGUOUS_VALUE":
            errors.append(f"formula-without-cache was not blocked: {result}")
        else:
            passed += 1

        # 3. Snapshot fingerprint drift blocks promotion.
        request = _request("s03", "metric_value")
        mapping = _metric_mapping(request, snapshot, "E2")
        mapping["snapshot_sha256"] = "0" * 64
        result = resolve_request(request, mapping, snapshot)
        if result.get("status") != "blocked" or result.get("blockers", [{}])[0].get("code") != "MANUAL_REVIEW_REQUIRED":
            errors.append(f"stale mapping fingerprint was not blocked: {result}")
        else:
            passed += 1

        # 4. Plain chart mapping resolves only explicitly mapped cells.
        request = _request("s04", "chart_series")
        mapping = _chart_mapping(request, snapshot, bounds=False)
        result = resolve_request(request, mapping, snapshot)
        series = result.get("payload", {}).get("series", [])
        if result.get("status") != "resolved" or len(series) != 1 or [p["y"] for p in series[0]["points"]] != [10.0, 13.0, 17.0] or validate_result(request, result):
            errors.append(f"plain chart mapping failed: {result}")
        else:
            passed += 1

        # 5. Required uncertainty resolves when lower/upper columns are mapped.
        request = _request("s05", "chart_series", uncertainty=True)
        mapping = _chart_mapping(request, snapshot, bounds=True)
        result = resolve_request(request, mapping, snapshot)
        first = result.get("payload", {}).get("series", [{}])[0].get("points", [{}])[0]
        if result.get("status") != "resolved" or first.get("lower") != 8.0 or first.get("upper") != 12.0 or result.get("verification", {}).get("uncertainty_preserved") is not True:
            errors.append(f"interval chart mapping failed: {result}")
        else:
            passed += 1

        # 6. Required uncertainty without bounds/scenario roles is blocked.
        request = _request("s06", "chart_series", uncertainty=True)
        mapping = _chart_mapping(request, snapshot, bounds=False)
        result = resolve_request(request, mapping, snapshot)
        if result.get("status") != "blocked" or result.get("blockers", [{}])[0].get("code") != "INSUFFICIENT_EVIDENCE":
            errors.append(f"missing uncertainty mapping was not blocked: {result}")
        else:
            passed += 1

    return errors, {"passed": passed, "total": total}


def main() -> int:
    errors, stats = validate_all()
    if errors:
        print(f"FAIL data resolver: {stats['passed']}/{stats['total']}")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"PASS data resolver: {stats['passed']}/{stats['total']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
