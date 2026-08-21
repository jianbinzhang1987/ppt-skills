#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from asset_resolver import resolve_request as resolve_asset
from build_resolution_plan_v2 import build_fixture as build_resolution_plan
from content_resolver import resolve_request as resolve_content
from data_resolver import resolve_request as resolve_data
from document_resolver import resolve_request as resolve_document
from resolution_results import validate_result
from select_expressions import ROOT, load
from source_resolver import resolve_fixture as resolve_sources


def _blocked(request: dict, message: str, *, code="MANUAL_REVIEW_REQUIRED"):
    return {
        "schema_version": "0.1.0",
        "id": f"result.{request['deck_id']}.{request['slide_id']}.{request['request_type']}",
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
        "blockers": [{"code": code, "message": message}],
    }


def _load_optional(directory: Path | None, request_id: str):
    if directory is None:
        return None
    path = directory / f"{request_id}.json"
    if not path.exists():
        return None
    return load(path)


def _normalize_dir(path: Path | None, fixture: Path, default_name: str):
    if path is not None:
        return path.expanduser().resolve()
    candidate = fixture / default_name
    return candidate if candidate.exists() else None


def run_fixture(
    fixture: Path,
    *,
    source_root: Path | None = None,
    mapping_dir: Path | None = None,
    draft_dir: Path | None = None,
):
    requests, plan_diagnostics = build_resolution_plan(fixture)
    if plan_diagnostics:
        return {
            "schema_version": "0.1.0",
            "deck_id": load(fixture / "deck-brief.json")["deck_id"],
            "status": "failed",
            "snapshots": [],
            "results": [],
            "diagnostics": plan_diagnostics,
            "summary": {"requests": len(requests), "resolved": 0, "blocked": 0},
        }

    source_refs = sorted(
        {source_ref for request in requests for source_ref in request.get("source_refs", [])}
    )
    snapshots = resolve_sources(fixture, source_refs, source_root)
    snapshots_by_ref = {snapshot["source_ref"]: snapshot for snapshot in snapshots}

    mapping_dir = _normalize_dir(mapping_dir, fixture, "mappings")
    draft_dir = _normalize_dir(draft_dir, fixture, "drafts")
    results = []
    diagnostics = []

    for request in requests:
        if request["resolver"] == "data":
            mapping = _load_optional(mapping_dir, request["id"])
            if mapping is None:
                result = _blocked(
                    request,
                    "No explicit Data Mapping Contract exists for this request. The runner will not infer workbook columns/cells.",
                )
            else:
                snapshot = snapshots_by_ref.get(mapping.get("source_ref"))
                if snapshot is None:
                    result = _blocked(
                        request,
                        f"Data Mapping references source_ref={mapping.get('source_ref')!r}, but no Source Snapshot exists.",
                        code="SOURCE_NOT_FOUND",
                    )
                else:
                    result = resolve_data(request, mapping, snapshot)

        elif request["resolver"] == "document":
            request_snapshots = [
                snapshots_by_ref[source_ref]
                for source_ref in request.get("source_refs", [])
                if source_ref in snapshots_by_ref
            ]
            draft = _load_optional(draft_dir, request["id"])
            result = resolve_document(request, request_snapshots, draft)

        elif request["resolver"] == "content":
            draft = _load_optional(draft_dir, request["id"])
            if draft is None:
                result = _blocked(
                    request,
                    "No independently reviewed Content Draft exists for this request.",
                )
            else:
                result = resolve_content(request, draft)

        elif request["resolver"] == "asset":
            request_snapshots = [
                snapshots_by_ref[source_ref]
                for source_ref in request.get("source_refs", [])
                if source_ref in snapshots_by_ref
            ]
            result = resolve_asset(request, request_snapshots)
        else:
            result = _blocked(
                request,
                f"Unsupported resolver={request.get('resolver')!r}.",
                code="MANUAL_REVIEW_REQUIRED",
            )

        gate_errors = validate_result(request, result)
        if gate_errors:
            diagnostics.append(
                {
                    "code": "SOURCE_FIDELITY_CONFLICT",
                    "severity": "error",
                    "owner": "qa",
                    "message": f"Resolution result failed Promotion Gate validation for request={request['id']}.",
                    "details": {"errors": gate_errors, "result_id": result.get("id")},
                }
            )
        results.append(result)

    counts = Counter(result.get("status") for result in results)
    return {
        "schema_version": "0.1.0",
        "deck_id": load(fixture / "deck-brief.json")["deck_id"],
        "status": "failed" if diagnostics else ("resolved" if counts.get("blocked", 0) == 0 else "resolution_required"),
        "snapshots": snapshots,
        "results": results,
        "diagnostics": diagnostics,
        "summary": {
            "requests": len(requests),
            "resolved": counts.get("resolved", 0),
            "blocked": counts.get("blocked", 0),
            "source_snapshots_resolved": sum(snapshot.get("status") == "resolved" for snapshot in snapshots),
            "source_snapshots_blocked": sum(snapshot.get("status") == "blocked" for snapshot in snapshots),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("fixture", nargs="?", default="fixtures/ceo-strategy")
    parser.add_argument("--source-root")
    parser.add_argument("--mapping-dir")
    parser.add_argument("--draft-dir")
    args = parser.parse_args()

    fixture = Path(args.fixture)
    if not fixture.is_absolute():
        fixture = ROOT / fixture
    source_root = Path(args.source_root).expanduser().resolve() if args.source_root else None
    mapping_dir = Path(args.mapping_dir).expanduser().resolve() if args.mapping_dir else None
    draft_dir = Path(args.draft_dir).expanduser().resolve() if args.draft_dir else None

    result = run_fixture(
        fixture,
        source_root=source_root,
        mapping_dir=mapping_dir,
        draft_dir=draft_dir,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result["status"] == "failed" else 0


if __name__ == "__main__":
    raise SystemExit(main())
