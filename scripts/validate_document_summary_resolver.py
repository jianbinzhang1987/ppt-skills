#!/usr/bin/env python3
from __future__ import annotations

import tempfile
from pathlib import Path

from docx import Document

from document_resolver import resolve_request
from resolution_results import validate_result
from source_resolver import resolve_source


def _source(source_id: str, path: str):
    return {
        "id": source_id,
        "type": "document",
        "title": source_id,
        "origin": {"path": path},
        "locator": {"section": "Evidence"},
        "trust": {"level": "authoritative", "verified": True},
        "rights": {"usage": "internal", "attribution_required": False},
    }


def _request():
    return {
        "schema_version": "0.1.0",
        "id": "resolve.doc.s01.document_content",
        "deck_id": "document_summary_test",
        "slide_id": "s01",
        "resolver": "document",
        "request_type": "document_content",
        "source_refs": ["src.a", "src.b"],
        "proof_refs": ["proof.a", "proof.b"],
        "required_output": {"fields": ["source_summaries", "citations"]},
        "fidelity": {"allow_invention": False, "preserve_source_semantics": True},
        "status": "pending",
    }


def _draft():
    return {
        "schema_version": "0.1.0",
        "id": "draft.doc.s01",
        "request_id": "resolve.doc.s01.document_content",
        "draft_type": "source_summaries",
        "author": {"type": "model", "id": "writer-model"},
        "source_summaries": [
            {"source_ref": "src.a", "text": "Source A establishes the earlier baseline."},
            {"source_ref": "src.b", "text": "Source B identifies the remaining evidence gap."},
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
    total = 2

    with tempfile.TemporaryDirectory(prefix="ppt-skills-doc-summary-") as tmp:
        root = Path(tmp)
        fixture = root / "fixture"
        fixture.mkdir()
        snapshots = []
        for source_id, filename, text in (
            ("src.a", "a.docx", "Baseline evidence from source A."),
            ("src.b", "b.docx", "Gap evidence from source B."),
        ):
            path = root / filename
            doc = Document()
            doc.add_heading("Evidence", level=1)
            doc.add_paragraph(text)
            doc.save(path)
            snapshots.append(resolve_source(fixture, _source(source_id, filename), root))

        request = _request()
        draft = _draft()
        result = resolve_request(request, snapshots, draft)
        entries = result.get("payload", {}).get("entries", [])
        summary_sources = [entry.get("source_ref") for entry in entries if entry.get("mode") == "summary"]
        citation_sources = [entry.get("source_ref") for entry in entries if entry.get("mode") == "citation"]
        if (
            result.get("status") != "resolved"
            or summary_sources != ["src.a", "src.b"]
            or citation_sources != ["src.a", "src.b"]
            or validate_result(request, result)
        ):
            errors.append(f"approved source-summary draft failed: {result}")
        else:
            passed += 1

        draft = _draft()
        draft["review"]["reviewer_id"] = draft["author"]["id"]
        result = resolve_request(request, snapshots, draft)
        if result.get("status") != "blocked":
            errors.append(f"self-reviewed source summaries were not blocked: {result}")
        else:
            passed += 1

    return errors, {"passed": passed, "total": total}


def main() -> int:
    errors, stats = validate_all()
    if errors:
        print(f"FAIL document summary resolver: {stats['passed']}/{stats['total']}")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"PASS document summary resolver: {stats['passed']}/{stats['total']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
