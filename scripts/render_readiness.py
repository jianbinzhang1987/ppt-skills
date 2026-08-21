#!/usr/bin/env python3
from __future__ import annotations

from collections import Counter
from pathlib import Path

from compile_assets import compile_fixture as compile_assets
from compile_charts import compile_fixture as compile_charts
from compile_diagrams import compile_fixture as compile_diagrams
from compile_matrices import compile_fixture as compile_matrices
from compile_messages import compile_fixture as compile_messages
from compile_metrics import compile_fixture as compile_metrics
from compile_frameworks import compile_fixture as compile_frameworks
from compile_documents import compile_fixture as compile_documents
from compile_timelines import compile_fixture as compile_timelines
from select_expressions import ROOT, select_fixture


COMPILERS = {
    "chart": compile_charts,
    "diagram": compile_diagrams,
    "timeline": compile_timelines,
    "matrix": compile_matrices,
    "asset": compile_assets,
    "metric": compile_metrics,
    "message": compile_messages,
    "framework": compile_frameworks,
    "document": compile_documents,
}


def readiness_for_fixture(fixture: Path):
    selections = {x["slide_id"]: x for x in select_fixture(fixture)}
    compiled = {}
    diagnostics = []

    for compiler_name, compiler in COMPILERS.items():
        contracts, compiler_diagnostics = compiler(fixture)
        diagnostics.extend((compiler_name, d) for d in compiler_diagnostics)
        for contract in contracts:
            status = "contract_ready"
            data_binding = contract.get("data_binding", {})
            if data_binding.get("status") == "semantic_only":
                status = "source_resolution_required" if compiler_name == "document" else "data_resolution_required"
            if contract.get("content_status") == "semantic_only":
                status = "content_resolution_required"
            if compiler_name == "asset" and contract.get("asset_binding", {}).get("status") != "source_resolved":
                status = "source_resolution_required"
            compiled[contract["slide_id"]] = {
                "compiler": compiler_name,
                "status": status,
                "contract": contract,
            }

    rows = []
    for sid, selection in selections.items():
        if "diagnostic" in selection:
            rows.append({
                "slide_id": sid,
                "expression_family": "unknown",
                "expression_id": "unknown",
                "status": "selection_error",
                "reason": selection["diagnostic"]["code"],
            })
            continue
        hit = compiled.get(sid)
        if hit:
            rows.append({
                "slide_id": sid,
                "expression_family": selection["expression_family"],
                "expression_id": selection["expression_id"],
                "status": hit["status"],
                "compiler": hit["compiler"],
                **({"reason": "source_data_unresolved"} if hit["status"] == "data_resolution_required" else {}),
                **({"reason": "supporting_content_unresolved"} if hit["status"] == "content_resolution_required" else {}),
                **({"reason": "source_content_unresolved"} if hit["status"] == "source_resolution_required" else {}),
            })
        else:
            rows.append({
                "slide_id": sid,
                "expression_family": selection["expression_family"],
                "expression_id": selection["expression_id"],
                "status": "compiler_missing",
                "reason": "no_expression_internal_compiler",
            })
    return rows, diagnostics


def summarize_all():
    fixture_dirs = sorted(
        p for p in (ROOT / "fixtures").iterdir()
        if p.is_dir() and (p / "deck-brief.json").exists()
    )
    all_rows = []
    diagnostics = []
    for fixture in fixture_dirs:
        rows, fixture_diagnostics = readiness_for_fixture(fixture)
        for row in rows:
            row = {"fixture": fixture.name, **row}
            all_rows.append(row)
        diagnostics.extend((fixture.name, compiler, d) for compiler, d in fixture_diagnostics)

    status_counts = Counter(row["status"] for row in all_rows)
    missing_families = Counter(
        row["expression_family"] for row in all_rows if row["status"] == "compiler_missing"
    )
    missing_archetypes = Counter(
        row["expression_id"] for row in all_rows if row["status"] == "compiler_missing"
    )
    return all_rows, diagnostics, status_counts, missing_families, missing_archetypes


def main() -> int:
    rows, diagnostics, statuses, missing_families, missing_archetypes = summarize_all()
    if diagnostics:
        print("COMPILER DIAGNOSTICS")
        for fixture, compiler, diagnostic in diagnostics:
            print(f"- {fixture}/{compiler}: {diagnostic['code']} {diagnostic['message']}")

    print("RENDER READINESS (contract-level)")
    print(f"- slides={len(rows)}")
    for status in ("contract_ready", "data_resolution_required", "content_resolution_required", "source_resolution_required", "compiler_missing", "selection_error"): 
        if statuses.get(status):
            print(f"- {status}={statuses[status]}")

    if missing_families:
        print("MISSING COMPILER FAMILIES")
        for family, count in missing_families.most_common():
            print(f"- {family}: {count}")
    if missing_archetypes:
        print("MISSING COMPILER ARCHETYPES")
        for archetype, count in missing_archetypes.most_common():
            print(f"- {archetype}: {count}")

    return 1 if diagnostics or statuses.get("selection_error") else 0


if __name__ == "__main__":
    raise SystemExit(main())
