#!/usr/bin/env python3
from __future__ import annotations

import tempfile
from pathlib import Path

from docx import Document

from document_resolver import resolve_request
from resolution_results import validate_result
from source_resolver import resolve_source


def _source(source_id, path):
    return {
        "id": source_id,
        "type": "document",
        "title": source_id,
        "origin": {"path": path},
        "locator": {"section": "Evidence"},
        "trust": {"level": "authoritative", "verified": True},
        "rights": {"usage": "internal", "attribution_required": False},
    }


def _request(slide_id, fields, sources):
    return {
        "schema_version": "0.1.0",
        "id": f"resolve.doc.{slide_id}.document_content",
        "deck_id": "doc_test",
        "slide_id": slide_id,
        "resolver": "document",
        "request_type": "document_content",
        "source_refs": sources,
        "proof_refs": [f"proof.{slide_id}"],
        "required_output": {"fields": fields},
        "fidelity": {"allow_invention": False, "preserve_source_semantics": True},
        "status": "pending",
    }


def validate_all():
    errors = []
    passed = 0
    total = 4

    with tempfile.TemporaryDirectory(prefix="ppt-skills-doc-") as tmp:
        root = Path(tmp)
        fixture = root / "fixture"
        fixture.mkdir()

        snapshots = []
        for index in (1, 2):
            path = root / f"paper{index}.docx"
            doc = Document()
            doc.add_heading("Evidence", level=1)
            doc.add_paragraph(f"Evidence paragraph from paper {index}.")
            doc.add_heading("Other", level=1)
            doc.add_paragraph("Outside locator")
            doc.save(path)
            source = _source(f"src.paper{index}", path.name)
            snapshots.append(resolve_source(fixture, source, root))

        # 1. Citations-only request resolves deterministically.
        request = _request("s01", ["citations"], ["src.paper1", "src.paper2"])
        result = resolve_request(request, snapshots)
        entries = result.get("payload", {}).get("entries", [])
        if result.get("status") != "resolved" or [e.get("mode") for e in entries] != ["citation", "citation"] or validate_result(request, result):
            errors.append(f"citations-only request failed: {result}")
        else:
            passed += 1

        # 2. Source summaries require semantic Content Resolver; deterministic document resolver blocks.
        request = _request("s02", ["source_summaries", "citations"], ["src.paper1", "src.paper2"])
        result = resolve_request(request, snapshots)
        if result.get("status") != "blocked" or result.get("blockers", [{}])[0].get("code") != "MANUAL_REVIEW_REQUIRED":
            errors.append(f"summary request was not delegated/blocked: {result}")
        else:
            passed += 1

        # 3. Missing required snapshot is blocked.
        request = _request("s03", ["citations"], ["src.paper1", "src.missing"])
        result = resolve_request(request, snapshots)
        if result.get("status") != "blocked" or result.get("blockers", [{}])[0].get("code") != "SOURCE_NOT_FOUND":
            errors.append(f"missing snapshot was not blocked: {result}")
        else:
            passed += 1

        # 4. A citation-only result cannot satisfy a request that explicitly requires summaries.
        summary_request = _request("s04", ["source_summaries", "citations"], ["src.paper1", "src.paper2"])
        citation_request = _request("s04", ["citations"], ["src.paper1", "src.paper2"])
        citation_request["id"] = summary_request["id"]
        result = resolve_request(citation_request, snapshots)
        result["request_id"] = summary_request["id"]
        result["request_type"] = summary_request["request_type"]
        gate_errors = validate_result(summary_request, result)
        if not any("missing attributable summaries" in error for error in gate_errors):
            errors.append(f"Promotion Gate accepted citation-only result for summary request: {gate_errors}")
        else:
            passed += 1

    return errors, {"passed": passed, "total": total}


def main() -> int:
    errors, stats = validate_all()
    if errors:
        print(f"FAIL document resolver: {stats['passed']}/{stats['total']}")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"PASS document resolver: {stats['passed']}/{stats['total']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
