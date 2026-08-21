#!/usr/bin/env python3
from __future__ import annotations

from content_resolver import resolve_request
from resolution_results import validate_result


def _request():
    return {
        "schema_version": "0.1.0",
        "id": "resolve.content.s01.supporting_summary",
        "deck_id": "content_test",
        "slide_id": "s01",
        "resolver": "content",
        "request_type": "supporting_summary",
        "source_refs": ["src.revenue", "src.retention", "src.forecast"],
        "proof_refs": ["proof.summary", "proof.revenue", "proof.retention", "proof.forecast"],
        "required_output": {"fields": ["supporting_summary"]},
        "fidelity": {"allow_invention": False, "preserve_source_semantics": True},
        "status": "pending",
    }


def _draft():
    return {
        "schema_version": "0.1.0",
        "id": "draft.content.s01",
        "request_id": "resolve.content.s01.supporting_summary",
        "draft_type": "supporting_summary",
        "author": {"type": "model", "id": "writer-model"},
        "supporting_items": [
            {
                "text": "收入低于目标主要来自中型客户续费下滑。",
                "evidence_refs": ["proof.revenue", "proof.retention"],
                "source_refs": ["src.revenue", "src.retention"],
            },
            {
                "text": "下半年基准情景仍可恢复，但需要提前执行挽回计划。",
                "evidence_refs": ["proof.forecast"],
                "source_refs": ["src.forecast"],
            },
        ],
        "review": {
            "status": "approved",
            "reviewer_type": "independent_model",
            "reviewer_id": "critic-model",
            "no_invention": True,
            "source_semantics_preserved": True,
            "evidence_checked": True,
        },
    }


def validate_all():
    errors = []
    passed = 0
    total = 4

    request = _request()

    # 1. Independent-reviewed, fully attributed summary resolves and passes Promotion Gate.
    draft = _draft()
    result = resolve_request(request, draft)
    if result.get("status") != "resolved" or validate_result(request, result):
        errors.append(f"valid content draft failed: {result}")
    else:
        passed += 1

    # 2. Self-review is rejected.
    draft = _draft()
    draft["review"]["reviewer_id"] = draft["author"]["id"]
    result = resolve_request(request, draft)
    if result.get("status") != "blocked" or result.get("blockers", [{}])[0].get("code") != "MANUAL_REVIEW_REQUIRED":
        errors.append(f"self-reviewed content was not blocked: {result}")
    else:
        passed += 1

    # 3. Evidence outside the request proof closure is rejected.
    draft = _draft()
    draft["supporting_items"][0]["evidence_refs"] = ["proof.unknown"]
    result = resolve_request(request, draft)
    if result.get("status") != "blocked":
        errors.append(f"unknown evidence reference was not blocked: {result}")
    else:
        passed += 1

    # 4. Unapproved review is rejected.
    draft = _draft()
    draft["review"]["status"] = "pending"
    result = resolve_request(request, draft)
    if result.get("status") != "blocked":
        errors.append(f"pending review was not blocked: {result}")
    else:
        passed += 1

    return errors, {"passed": passed, "total": total}


def main() -> int:
    errors, stats = validate_all()
    if errors:
        print(f"FAIL content resolver: {stats['passed']}/{stats['total']}")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"PASS content resolver: {stats['passed']}/{stats['total']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
