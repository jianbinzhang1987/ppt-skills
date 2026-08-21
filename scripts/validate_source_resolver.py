#!/usr/bin/env python3
from __future__ import annotations

import base64
import tempfile
from pathlib import Path

from docx import Document
from jsonschema import Draft202012Validator
from openpyxl import Workbook
from reportlab.pdfgen import canvas

from select_expressions import ROOT, load
from source_resolver import resolve_source


VALIDATOR = Draft202012Validator(load(ROOT / "schemas" / "source-snapshot.schema.json"))


def _source(source_id, source_type, path, locator=None):
    return {
        "id": source_id,
        "type": source_type,
        "title": source_id,
        "origin": {"path": path},
        **({"locator": locator} if locator else {}),
        "trust": {"level": "authoritative", "verified": True},
        "rights": {"usage": "internal", "attribution_required": False},
    }


def _schema_errors(snapshot):
    return [error.message for error in VALIDATOR.iter_errors(snapshot)]


def validate_all():
    errors = []
    passed = 0
    total = 6

    with tempfile.TemporaryDirectory(prefix="ppt-skills-source-") as tmp:
        root = Path(tmp)
        fixture = root / "fixture"
        fixture.mkdir()

        # Workbook: preserve cached/raw value slots and formulas; no chart-series inference.
        workbook_path = root / "metrics.xlsx"
        wb = Workbook()
        ws = wb.active
        ws.title = "Data"
        ws["A1"] = "Metric"
        ws["B1"] = "Value"
        ws["A2"] = "Latency"
        ws["B2"] = 42.5
        ws["A3"] = "Double"
        ws["B3"] = "=B2*2"
        wb.save(workbook_path)
        snap = resolve_source(
            fixture,
            _source("src.xlsx", "workbook", "metrics.xlsx", {"sheet": "Data", "range": "A1:B3"}),
            root,
        )
        schema = _schema_errors(snap)
        rows = snap.get("extraction", {}).get("payload", {}).get("rows", [])
        if schema or snap.get("status") != "resolved" or len(rows) != 3:
            errors.append(f"workbook snapshot failed: schema={schema} snapshot={snap}")
        elif rows[2][1].get("formula") != "=B2*2":
            errors.append("workbook snapshot did not preserve formula")
        elif rows[1][1].get("value") != 42.5:
            errors.append("workbook snapshot changed numeric value")
        else:
            passed += 1

        # DOCX: section locator stops at the next heading.
        docx_path = root / "brief.docx"
        doc = Document()
        doc.add_heading("Overview", level=1)
        doc.add_paragraph("Outside target section")
        doc.add_heading("Metrics", level=1)
        doc.add_paragraph("Target paragraph one")
        doc.add_paragraph("Target paragraph two")
        doc.add_heading("Appendix", level=1)
        doc.add_paragraph("Should not be included")
        doc.save(docx_path)
        snap = resolve_source(
            fixture,
            _source("src.docx", "document", "brief.docx", {"section": "Metrics"}),
            root,
        )
        paragraphs = snap.get("extraction", {}).get("payload", {}).get("paragraphs", [])
        if _schema_errors(snap) or snap.get("status") != "resolved":
            errors.append("DOCX snapshot failed to resolve")
        elif "Target paragraph one" not in paragraphs or "Should not be included" in paragraphs:
            errors.append(f"DOCX section locator extracted wrong paragraphs: {paragraphs}")
        else:
            passed += 1

        # PDF: page locator must constrain pdftotext extraction.
        pdf_path = root / "paper.pdf"
        pdf = canvas.Canvas(str(pdf_path))
        pdf.drawString(72, 720, "Page one content")
        pdf.showPage()
        pdf.drawString(72, 720, "Target page two evidence")
        pdf.showPage()
        pdf.save()
        snap = resolve_source(
            fixture,
            _source("src.pdf", "pdf", "paper.pdf", {"page": 2}),
            root,
        )
        text = snap.get("extraction", {}).get("payload", {}).get("text", "")
        if _schema_errors(snap) or snap.get("status") != "resolved":
            errors.append("PDF snapshot failed to resolve")
        elif "Target page two evidence" not in text or "Page one content" in text:
            errors.append(f"PDF page locator extracted wrong text: {text!r}")
        else:
            passed += 1

        # Image: source is fingerprinted and bound, never interpreted here.
        image_path = root / "capture.png"
        image_path.write_bytes(base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Y9Zl1sAAAAASUVORK5CYII="
        ))
        snap = resolve_source(
            fixture,
            _source("src.image", "image", "capture.png", {"anchor": "approved"}),
            root,
        )
        if _schema_errors(snap) or snap.get("status") != "resolved":
            errors.append("image snapshot failed to resolve")
        elif snap.get("extraction", {}).get("payload_kind") != "asset" or not snap.get("fingerprint", {}).get("sha256"):
            errors.append("image snapshot did not preserve asset binding/fingerprint")
        else:
            passed += 1

        # Missing source is a valid blocked snapshot, never an exception/fabricated payload.
        snap = resolve_source(
            fixture,
            _source("src.missing", "workbook", "missing.xlsx", {"sheet": "Data", "range": "A1:B2"}),
            root,
        )
        if _schema_errors(snap) or snap.get("status") != "blocked" or snap.get("blockers", [{}])[0].get("code") != "SOURCE_NOT_FOUND":
            errors.append("missing source did not produce SOURCE_NOT_FOUND blocked snapshot")
        else:
            passed += 1

        # Bad locator is also blocked explicitly.
        snap = resolve_source(
            fixture,
            _source("src.bad_locator", "workbook", "metrics.xlsx", {"sheet": "MissingSheet", "range": "A1:B2"}),
            root,
        )
        if _schema_errors(snap) or snap.get("status") != "blocked" or snap.get("blockers", [{}])[0].get("code") != "LOCATOR_NOT_FOUND":
            errors.append("bad workbook locator did not produce LOCATOR_NOT_FOUND")
        else:
            passed += 1

    return errors, {"passed": passed, "total": total}


def main() -> int:
    errors, stats = validate_all()
    if errors:
        print(f"FAIL source resolver: {stats['passed']}/{stats['total']}")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"PASS source resolver: {stats['passed']}/{stats['total']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
