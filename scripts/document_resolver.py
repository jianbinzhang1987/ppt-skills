#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from content_resolver import validate_content_draft
from resolution_results import validate_result
from select_expressions import load


def _blocked(request: dict, code: str, message: str, source_ref: str | None = None):
    blocker = {"code": code, "message": message}
    if source_ref:
        blocker["source_ref"] = source_ref
    return {
        "schema_version": "0.1.0",
        "id": f"result.{request['deck_id']}.{request['slide_id']}.document_content",
        "request_id": request["id"],
        "deck_id": request["deck_id"],
        "slide_id": request["slide_id"],
        "resolver": "document",
        "request_type": "document_content",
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


def _locator(snapshot: dict):
    locator = snapshot.get("locator", {})
    if not locator:
        return None
    return ", ".join(f"{key}:{value}" for key, value in locator.items())


def _lineage(snapshot: dict, notes: str):
    locator = _locator(snapshot)
    return {
        "source_ref": snapshot["source_ref"],
        "method": "text_extract",
        **({"locator": locator} if locator else {}),
        "notes": notes,
    }


def resolve_request(request: dict, snapshots: list[dict], draft: dict | None = None):
    if request.get("resolver") != "document" or request.get("request_type") != "document_content":
        return _blocked(
            request,
            "MANUAL_REVIEW_REQUIRED",
            "Document Resolver only supports document_content requests.",
        )

    snapshots_by_ref = {snapshot.get("source_ref"): snapshot for snapshot in snapshots}
    required_sources = list(request.get("source_refs", []))
    for source_ref in required_sources:
        snapshot = snapshots_by_ref.get(source_ref)
        if not snapshot:
            return _blocked(
                request,
                "SOURCE_NOT_FOUND",
                "No Source Snapshot was supplied for the required document source.",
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
                blocker.get("message", "Required source snapshot is blocked."),
                source_ref,
            )

    required_fields = set(request.get("required_output", {}).get("fields", []))
    entries = []
    lineage = []

    if "source_summaries" in required_fields:
        if draft is None:
            return _blocked(
                request,
                "MANUAL_REVIEW_REQUIRED",
                "Request requires attributable source summaries. Resolved Source Snapshots exist, but an independently reviewed Content Draft is required before promotion.",
            )
        draft_errors = validate_content_draft(request, draft, "source_summaries")
        summaries = draft.get("source_summaries", [])
        allowed_sources = set(required_sources)
        seen_sources = set()
        for index, summary in enumerate(summaries):
            source_ref = summary.get("source_ref")
            if source_ref not in allowed_sources:
                draft_errors.append(
                    f"source_summaries[{index}] references source outside request: {source_ref!r}"
                )
            if source_ref in seen_sources:
                draft_errors.append(
                    f"source_summaries contains duplicate source_ref={source_ref!r}"
                )
            seen_sources.add(source_ref)
        missing = allowed_sources - seen_sources
        if missing:
            draft_errors.append(
                f"source_summaries missing required source(s): {sorted(missing)}"
            )
        if draft_errors:
            return _blocked(
                request,
                "MANUAL_REVIEW_REQUIRED",
                "Content Draft failed independent-review/attribution validation: " + "; ".join(draft_errors),
            )

        summary_by_source = {summary["source_ref"]: summary for summary in summaries}
        review = draft["review"]
        for source_ref in required_sources:
            snapshot = snapshots_by_ref[source_ref]
            summary = summary_by_source[source_ref]
            entries.append({
                "source_ref": source_ref,
                "mode": "summary",
                "text": summary["text"],
                **({"locator": summary["locator"]} if summary.get("locator") else {}),
            })
            if "citations" in required_fields:
                citation = {"source_ref": source_ref, "mode": "citation"}
                locator = _locator(snapshot)
                if locator:
                    citation["locator"] = locator
                entries.append(citation)
            lineage.append(
                _lineage(
                    snapshot,
                    f"Summary draft author={draft['author']['id']}; independent reviewer={review['reviewer_id']} ({review['reviewer_type']}).",
                )
            )
    else:
        for source_ref in required_sources:
            snapshot = snapshots_by_ref[source_ref]
            entry = {"source_ref": source_ref, "mode": "citation"}
            locator = _locator(snapshot)
            if locator:
                entry["locator"] = locator
            entries.append(entry)
            lineage.append(
                _lineage(
                    snapshot,
                    "Citation was created from the resolved Source Snapshot locator; no summary or excerpt text was generated.",
                )
            )

    result = {
        "schema_version": "0.1.0",
        "id": f"result.{request['deck_id']}.{request['slide_id']}.document_content",
        "request_id": request["id"],
        "deck_id": request["deck_id"],
        "slide_id": request["slide_id"],
        "resolver": "document",
        "request_type": "document_content",
        "status": "resolved",
        "source_refs": required_sources,
        "proof_refs": list(request.get("proof_refs", [])),
        "payload": {"entries": entries},
        "lineage": lineage,
        "verification": {
            "source_refs_match": True,
            "no_invention": True,
            "source_semantics_preserved": True,
            "citations_verified": True,
        },
    }
    gate_errors = validate_result(request, result)
    if gate_errors:
        return _blocked(
            request,
            "MANUAL_REVIEW_REQUIRED",
            "Generated document result failed Promotion Gate validation: " + "; ".join(gate_errors),
        )
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("request")
    parser.add_argument("snapshots")
    parser.add_argument("--draft")
    args = parser.parse_args()
    request = load(Path(args.request))
    snapshots = load(Path(args.snapshots))
    if isinstance(snapshots, dict) and "snapshots" in snapshots:
        snapshots = snapshots["snapshots"]
    draft = load(Path(args.draft)) if args.draft else None
    print(json.dumps(resolve_request(request, snapshots, draft), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
