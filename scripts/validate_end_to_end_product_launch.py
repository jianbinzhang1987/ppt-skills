#!/usr/bin/env python3
from __future__ import annotations

import base64
import json
import tempfile
from pathlib import Path

from openpyxl import Workbook
from openpyxl.utils import get_column_letter, range_boundaries

from build_resolution_plan_v2 import build_fixture as build_resolution_plan
from compile_deck import compile_fixture
from render_compiled_debug import render_fixture
from run_resolution import run_fixture
from select_expressions import ROOT, load
from source_resolver import resolve_fixture as resolve_sources


PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Y9Zl1sAAAAASUVORK5CYII="
)


def _source_range(source):
    locator = source.get("locator", {})
    cell_range = locator.get("range", "A1:D8")
    try:
        return range_boundaries(cell_range)
    except Exception:
        return range_boundaries("A1:D8")


def _create_workbook(path: Path, source: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    sheet = source.get("locator", {}).get("sheet", "Data")
    min_col, min_row, max_col, max_row = _source_range(source)
    if max_col - min_col + 1 < 4:
        max_col = min_col + 3
    if max_row - min_row + 1 < 4:
        max_row = min_row + 3

    wb = Workbook()
    ws = wb.active
    ws.title = sheet
    category_col = min_col
    value_col = min_col + 1
    lower_col = min_col + 2
    upper_col = min_col + 3

    ws.cell(min_row, category_col, "Period")
    ws.cell(min_row, value_col, "Value")
    ws.cell(min_row, lower_col, "Lower")
    ws.cell(min_row, upper_col, "Upper")
    for offset, value in enumerate((12.0, 18.0, 27.0), start=1):
        row = min_row + offset
        ws.cell(row, category_col, f"P{offset}")
        ws.cell(row, value_col, value)
        ws.cell(row, lower_col, value - 2)
        ws.cell(row, upper_col, value + 2)
    wb.save(path)


def _create_asset(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(PNG_BYTES)


def _mapping_for(request: dict, source: dict, snapshot: dict):
    min_col, min_row, max_col, _ = _source_range(source)
    category_col = get_column_letter(min_col)
    value_col = get_column_letter(min_col + 1 if max_col >= min_col + 1 else min_col)

    if request["request_type"] == "metric_value":
        return {
            "schema_version": "0.1.0",
            "id": f"mapping.{request['slide_id']}",
            "request_id": request["id"],
            "source_ref": source["id"],
            "snapshot_id": snapshot["id"],
            "snapshot_sha256": snapshot["fingerprint"]["sha256"],
            "mapping_type": "metric_cell",
            "metric": {
                "value_cell": f"{value_col}{min_row + 1}",
                "unit": "ms",
                "label": "Validated task response",
            },
        }

    series = {
        "id": "actual",
        "label": "Validated benchmark",
        "value_column": value_col,
    }
    if request.get("fidelity", {}).get("required_uncertainty"):
        series["lower_column"] = get_column_letter(min_col + 2)
        series["upper_column"] = get_column_letter(min_col + 3)

    return {
        "schema_version": "0.1.0",
        "id": f"mapping.{request['slide_id']}",
        "request_id": request["id"],
        "source_ref": source["id"],
        "snapshot_id": snapshot["id"],
        "snapshot_sha256": snapshot["fingerprint"]["sha256"],
        "mapping_type": "chart_table",
        "chart": {
            "data_start_row": min_row + 1,
            "data_end_row": min_row + 3,
            "category_column": category_col,
            "series": [series],
        },
    }


def validate_all():
    errors = []
    fixture = ROOT / "fixtures" / "product-launch"
    requests, diagnostics = build_resolution_plan(fixture)
    if diagnostics:
        return ["product-launch resolution plan has diagnostics"], {"requests": len(requests)}

    expected_resolvers = {"data", "asset"}
    actual_resolvers = {request["resolver"] for request in requests}
    if not actual_resolvers.issubset(expected_resolvers):
        return [
            f"product-launch e2e unexpectedly requires resolver(s): {sorted(actual_resolvers - expected_resolvers)}"
        ], {"requests": len(requests)}

    sources = {source["id"]: source for source in load(fixture / "sources.json")}

    with tempfile.TemporaryDirectory(prefix="ppt-skills-e2e-product-") as tmp:
        root = Path(tmp)
        source_root = root / "sources"
        mapping_dir = root / "mappings"
        preview_dir = root / "preview"
        mapping_dir.mkdir(parents=True)

        used_source_refs = sorted(
            {source_ref for request in requests for source_ref in request.get("source_refs", [])}
        )
        for source_ref in used_source_refs:
            source = sources.get(source_ref)
            if not source:
                errors.append(f"request references unknown source={source_ref}")
                continue
            raw_path = source.get("origin", {}).get("path")
            if not raw_path:
                errors.append(f"source={source_ref} has no local origin.path")
                continue
            path = source_root / raw_path
            if source["type"] == "workbook":
                _create_workbook(path, source)
            elif source["type"] == "image":
                _create_asset(path)
            else:
                errors.append(
                    f"product-launch e2e source={source_ref} type={source['type']} is not covered by deterministic temp-source generator"
                )
        if errors:
            return errors, {"requests": len(requests)}

        snapshots = resolve_sources(fixture, used_source_refs, source_root)
        snapshots_by_ref = {snapshot["source_ref"]: snapshot for snapshot in snapshots}
        blocked_snapshots = [snapshot for snapshot in snapshots if snapshot.get("status") != "resolved"]
        if blocked_snapshots:
            return [f"generated product-launch test sources did not resolve: {blocked_snapshots}"], {
                "requests": len(requests)
            }

        for request in requests:
            if request["resolver"] != "data":
                continue
            workbook_refs = [
                source_ref
                for source_ref in request["source_refs"]
                if source_ref in sources and sources[source_ref]["type"] == "workbook"
            ]
            if not workbook_refs:
                errors.append(
                    f"data request={request['id']} has no workbook source for deterministic e2e mapping"
                )
                continue
            source_ref = workbook_refs[0]
            mapping = _mapping_for(
                request,
                sources[source_ref],
                snapshots_by_ref[source_ref],
            )
            (mapping_dir / f"{request['id']}.json").write_text(
                json.dumps(mapping, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        if errors:
            return errors, {"requests": len(requests)}

        run = run_fixture(
            fixture,
            source_root=source_root,
            mapping_dir=mapping_dir,
        )
        if run["diagnostics"]:
            errors.append(f"resolution runner diagnostics: {run['diagnostics']}")
        if run["status"] != "resolved":
            errors.append(f"resolution runner did not fully resolve product-launch: {run['summary']}")
        blocked_results = [result for result in run["results"] if result.get("status") != "resolved"]
        if blocked_results:
            errors.append(f"at least one product-launch result remained blocked: {blocked_results}")

        deck = compile_fixture(fixture, run["results"])
        if deck["build_status"] != "render_ready":
            errors.append(
                f"resolved product-launch did not promote to render_ready: "
                f"status={deck['build_status']} diagnostics={deck['diagnostics']}"
            )
        non_promoted = [
            slide
            for slide in deck["slides"]
            if slide["promotion_status"] not in {"not_required", "verified"}
        ]
        if non_promoted:
            errors.append(
                f"render-ready product-launch contains non-promoted slide(s): "
                f"{[(slide['slide_id'], slide['promotion_status']) for slide in non_promoted]}"
            )

        try:
            rendered, files, index = render_fixture(
                fixture,
                preview_dir,
                results=run["results"],
                allow_unresolved=False,
            )
        except RuntimeError as exc:
            errors.append(f"production debug render remained blocked after full resolution: {exc}")
            files, index = [], preview_dir / "index.html"

        if len(files) != 10 or not index.exists():
            errors.append(
                f"production debug render did not emit expected 10 slides/index: "
                f"files={len(files)} index={index.exists()}"
            )
        for path in files:
            if "UNRESOLVED · QA PREVIEW" in path.read_text(encoding="utf-8"):
                errors.append(
                    f"production debug SVG still contains unresolved watermark: {path.name}"
                )

        return errors, {
            "requests": len(requests),
            "data_requests": sum(request["resolver"] == "data" for request in requests),
            "asset_requests": sum(request["resolver"] == "asset" for request in requests),
            "resolved_results": sum(result.get("status") == "resolved" for result in run["results"]),
            "snapshots": len(snapshots),
            "slides": len(deck["slides"]),
            "debug_svgs": len(files),
        }


def main() -> int:
    errors, stats = validate_all()
    if errors:
        print(f"FAIL end-to-end product launch: {stats}")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"PASS end-to-end product launch: {stats}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
