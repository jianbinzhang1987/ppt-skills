#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from jsonschema import Draft202012Validator

from resolution_results import validate_result
from select_expressions import ROOT, load


DRAFT_VALIDATOR = Draft202012Validator(load(ROOT / "schemas" / "content-draft.schema.json"))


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


def validate_content_draft(request: dict, draft: dict, expected_type: str) -> list[str]:
    errors = []
    for error in DRAFT_VALIDATOR.iter_errors(draft):
        where = ".".join(str(x) for x in error.absolute_path) or "<root>"
        errors.append(f"SCHEMA {where}: {error.message}")
    if draft.get("request_id") != request.get("id"):
        errors.append("Draft request_id does not match Resolution Request.")
    if draft.get("draft_type") != expected_type:
        errors.append(
            f"Draft type={draft.get('draft_type')!r} does not match expected={expected_type!r}."
        )

    author = draft.get("author", {})
    review = draft.get("review", {})
    if review.get("status") != "approved":
        errors.append("Draft review status must be approved before promotion.")
    if review.get("reviewer_id") and review.get("reviewer_id") == author.get("id"):
        errors.append("Draft author and reviewer must be different identities.")
    for key in ("no_invention", "source_semantics_preserved", "evidence_checked"):
        if review.get(key) is not True:
            errors.append(f"Draft review requires {key}=true.")
    return errors


def resolve_request(request: dict, draft: dict):
    if request.get("resolver") != "content" or request.get("request_type") != "supporting_summary":
        return _blocked(
            request,
            "Content Resolver currently supports supporting_summary requests only.",
        )

    errors = validate_content_draft(request, draft, "supporting_summary")
    allowed_proofs = set(request.get("proof_refs", []))
    allowed_sources = set(request.get("source_refs", []))
    items = draft.get("supporting_items", [])
    for index, item in enumerate(items):
        evidence = set(item.get("evidence_refs", []))
        sources = set(item.get("source_refs", []))
        unknown_proofs = evidence - allowed_proofs
        unknown_sources = sources - allowed_sources
        if unknown_proofs:
            errors.append(
                f"supporting_items[{index}] references proof(s) outside request: {sorted(unknown_proofs)}"
            )
        if unknown_sources:
            errors.append(
                f"supporting_items[{index}] references source(s) outside request: {sorted(unknown_sources)}"
            )
    if errors:
        return _blocked(request, "Content Draft failed independent-review/attribution validation: " + "; ".join(errors))

    used_sources = sorted({source for item in items for source in item["source_refs"]})
    payload_items = [
        {"text": item["text"], "evidence_refs": list(item["evidence_refs"])}
        for item in items
    ]
    review = draft["review"]
    result = {
        "schema_version": "0.1.0",
        "id": f"result.{request['deck_id']}.{request['slide_id']}.supporting_summary",
        "request_id": request["id"],
        "deck_id": request["deck_id"],
        "slide_id": request["slide_id"],
        "resolver": "content",
        "request_type": "supporting_summary",
        "status": "resolved",
        "source_refs": used_sources,
        "proof_refs": list(request.get("proof_refs", [])),
        "payload": {"items": payload_items},
        "lineage": [
            {
                "source_ref": source_ref,
                "method": "manual_verified",
                "notes": (
                    f"Draft author={draft['author']['id']}; independent reviewer="
                    f"{review['reviewer_id']} ({review['reviewer_type']})."
                ),
            }
            for source_ref in used_sources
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
            "Resolved supporting summary failed Promotion Gate validation: " + "; ".join(gate_errors),
        )
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("request")
    parser.add_argument("draft")
    args = parser.parse_args()
    request = load(Path(args.request))
    draft = load(Path(args.draft))
    print(json.dumps(resolve_request(request, draft), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
