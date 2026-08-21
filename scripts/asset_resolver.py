#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from resolution_results import validate_result
from select_expressions import load


def _blocked(request: dict, code: str, message: str, source_ref: str | None = None):
    blocker = {"code": code, "message": message}
    if source_ref:
        blocker["source_ref"] = source_ref
    return {
        "schema_version": "0.1.0",
        "id": f"result.{request['deck_id']}.{request['slide_id']}.asset_binding",
        "request_id": request["id"],
        "deck_id": request["deck_id"],
        "slide_id": request["slide_id"],
        "resolver": "asset",
        "request_type": "asset_binding",
        "status": "blocked",
        "source_refs": list(request.get("source_refs", [])),
        "proof_refs": list(request.get("proof_refs", [])),
        "verification": {
            "source_refs_match": True,
            "no_invention": True,
            "source_semantics_preserved": True,
        },
        "blockers": [blocker],
    }


def resolve_request(request: dict, snapshots: list[dict]):
    if request.get("resolver") != "asset" or request.get("request_type") != "asset_binding":
        return _blocked(
            request,
            "MANUAL_REVIEW_REQUIRED",
            "Asset Resolver only supports asset_binding requests.",
        )

    required_sources = list(request.get("source_refs", []))
    if len(required_sources) != 1:
        return _blocked(
            request,
            "MANUAL_REVIEW_REQUIRED",
            "Asset binding must resolve exactly one source_ref per slide contract.",
        )
    source_ref = required_sources[0]
    snapshots_by_ref = {snapshot.get("source_ref"): snapshot for snapshot in snapshots}
    snapshot = snapshots_by_ref.get(source_ref)
    if not snapshot:
        return _blocked(
            request,
            "SOURCE_NOT_FOUND",
            "No Source Snapshot exists for the required visual asset.",
            source_ref,
        )
    if snapshot.get("status") != "resolved":
        blocker = snapshot.get("blockers", [{}])[0]
        code = blocker.get("code", "SOURCE_UNREADABLE")
        mapped = {
            "SOURCE_NOT_FOUND": "SOURCE_NOT_FOUND",
            "LOCATOR_NOT_FOUND": "LOCATOR_NOT_FOUND",
            "SOURCE_UNREADABLE": "SOURCE_UNREADABLE",
            "UNSUPPORTED_SOURCE_TYPE": "SOURCE_UNREADABLE",
            "MANUAL_REVIEW_REQUIRED": "MANUAL_REVIEW_REQUIRED",
        }.get(code, "SOURCE_UNREADABLE")
        return _blocked(
            request,
            mapped,
            blocker.get("message", "Visual asset snapshot is blocked."),
            source_ref,
        )
    if snapshot.get("source_type") != "image":
        return _blocked(
            request,
            "SOURCE_UNREADABLE",
            f"Asset binding requires image snapshot, got source_type={snapshot.get('source_type')!r}.",
            source_ref,
        )
    path = snapshot.get("path")
    fingerprint = snapshot.get("fingerprint")
    if not path or not fingerprint:
        return _blocked(
            request,
            "SOURCE_UNREADABLE",
            "Resolved asset snapshot is missing path/fingerprint.",
            source_ref,
        )

    rights = snapshot.get("rights", {})
    result = {
        "schema_version": "0.1.0",
        "id": f"result.{request['deck_id']}.{request['slide_id']}.asset_binding",
        "request_id": request["id"],
        "deck_id": request["deck_id"],
        "slide_id": request["slide_id"],
        "resolver": "asset",
        "request_type": "asset_binding",
        "status": "resolved",
        "source_refs": [source_ref],
        "proof_refs": list(request.get("proof_refs", [])),
        "payload": {
            "source_ref": source_ref,
            "path": path,
            "source_type": "image",
            "fingerprint": fingerprint,
            **({"usage": rights["usage"]} if rights.get("usage") else {}),
            "attribution_required": bool(rights.get("attribution_required", False)),
        },
        "lineage": [
            {
                "source_ref": source_ref,
                "method": "file_reference",
                "locator": str(snapshot.get("locator", {})),
                "notes": "Asset path and fingerprint are copied from a resolved Source Snapshot; no generated replacement is permitted.",
            }
        ],
        "verification": {
            "source_refs_match": True,
            "no_invention": True,
            "source_semantics_preserved": True,
        },
    }
    gate_errors = validate_result(request, result)
    if gate_errors:
        return _blocked(
            request,
            "MANUAL_REVIEW_REQUIRED",
            "Resolved asset binding failed Promotion Gate validation: " + "; ".join(gate_errors),
            source_ref,
        )
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("request")
    parser.add_argument("snapshots")
    args = parser.parse_args()
    request = load(Path(args.request))
    snapshots = load(Path(args.snapshots))
    if isinstance(snapshots, dict) and "snapshots" in snapshots:
        snapshots = snapshots["snapshots"]
    print(json.dumps(resolve_request(request, snapshots), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
