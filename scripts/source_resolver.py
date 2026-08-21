#!/usr/bin/env python3
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

from docx import Document
from jsonschema import Draft202012Validator
from openpyxl import load_workbook

from build_resolution_plan_v2 import build_fixture as build_resolution_plan
from select_expressions import ROOT, load


SNAPSHOT_VALIDATOR = Draft202012Validator(load(ROOT / "schemas" / "source-snapshot.schema.json"))
MAX_WORKBOOK_CELLS = 10000


def _json_value(value):
    if isinstance(value, (dt.datetime, dt.date, dt.time)):
        return value.isoformat()
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _fingerprint(path: Path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    stat = path.stat()
    return {
        "sha256": digest.hexdigest(),
        "size_bytes": stat.st_size,
        "modified_ns": stat.st_mtime_ns,
    }


def _blocked(source, code, message):
    snapshot = {
        "schema_version": "0.1.0",
        "id": f"snapshot.{source['id']}",
        "source_ref": source["id"],
        "source_type": source["type"],
        "status": "blocked",
        "locator": source.get("locator", {}),
        "trust": source["trust"],
        "rights": source.get("rights", {}),
        "blockers": [{"code": code, "message": message}],
    }
    return snapshot


def _path_candidates(fixture: Path, raw_path: str, source_root: Path | None):
    path = Path(raw_path).expanduser()
    if path.is_absolute():
        return [path]
    candidates = []
    for root in (source_root, fixture, ROOT):
        if root is not None:
            candidate = (root / path).resolve()
            if candidate not in candidates:
                candidates.append(candidate)
    return candidates


def resolve_source_path(fixture: Path, source: dict, source_root: Path | None = None):
    raw_path = source.get("origin", {}).get("path")
    if not raw_path:
        return None, []
    candidates = _path_candidates(fixture, raw_path, source_root)
    for candidate in candidates:
        if candidate.exists() and candidate.is_file():
            return candidate, candidates
    return None, candidates


def _extract_workbook(path: Path, source: dict):
    locator = source.get("locator", {})
    sheet = locator.get("sheet")
    cell_range = locator.get("range")
    if not sheet:
        raise LookupError("Workbook source requires locator.sheet for deterministic extraction.")

    wb_values = load_workbook(path, data_only=True, read_only=False)
    wb_formulas = load_workbook(path, data_only=False, read_only=False)
    try:
        if sheet not in wb_values.sheetnames:
            raise LookupError(f"Worksheet not found: {sheet}")
        ws_values = wb_values[sheet]
        ws_formulas = wb_formulas[sheet]
        if not cell_range:
            cell_range = ws_values.calculate_dimension()
        cells = ws_values[cell_range]
        formula_cells = ws_formulas[cell_range]
        if not isinstance(cells, tuple):
            cells = ((cells,),)
            formula_cells = ((formula_cells,),)
        elif cells and not isinstance(cells[0], tuple):
            cells = (cells,)
            formula_cells = (formula_cells,)

        flat_count = sum(len(row) for row in cells)
        if flat_count > MAX_WORKBOOK_CELLS:
            raise LookupError(
                f"Workbook locator expands to {flat_count} cells; maximum deterministic snapshot size is {MAX_WORKBOOK_CELLS}."
            )

        rows = []
        for value_row, formula_row in zip(cells, formula_cells):
            row = []
            for value_cell, formula_cell in zip(value_row, formula_row):
                formula = formula_cell.value if isinstance(formula_cell.value, str) and formula_cell.value.startswith("=") else None
                entry = {
                    "address": value_cell.coordinate,
                    "value": _json_value(value_cell.value),
                }
                if formula:
                    entry["formula"] = formula
                row.append(entry)
            rows.append(row)
        return {
            "method": "openpyxl",
            "payload_kind": "table",
            "payload": {"sheet": sheet, "range": cell_range, "rows": rows},
        }
    finally:
        wb_values.close()
        wb_formulas.close()


def _is_heading(paragraph):
    style = (paragraph.style.name or "") if paragraph.style else ""
    return style.lower().startswith("heading")


def _extract_docx(path: Path, source: dict):
    doc = Document(path)
    locator = source.get("locator", {})
    section = locator.get("section")
    anchor = locator.get("anchor")
    paragraphs = []
    all_paragraphs = [p for p in doc.paragraphs if p.text.strip()]

    if section:
        needle = section.strip().casefold()
        start = None
        for index, paragraph in enumerate(all_paragraphs):
            if needle == paragraph.text.strip().casefold() or needle in paragraph.text.strip().casefold():
                start = index
                break
        if start is None:
            raise LookupError(f"DOCX section locator not found: {section}")
        paragraphs.append(all_paragraphs[start].text.strip())
        for paragraph in all_paragraphs[start + 1 :]:
            if _is_heading(paragraph):
                break
            paragraphs.append(paragraph.text.strip())
    elif anchor:
        needle = anchor.strip().casefold()
        matches = [p.text.strip() for p in all_paragraphs if needle in p.text.strip().casefold()]
        if not matches:
            raise LookupError(f"DOCX anchor locator not found: {anchor}")
        paragraphs = matches
    else:
        paragraphs = [p.text.strip() for p in all_paragraphs]

    tables = []
    for table_index, table in enumerate(doc.tables):
        table_rows = []
        for row in table.rows:
            table_rows.append([cell.text.strip() for cell in row.cells])
        tables.append({"index": table_index, "rows": table_rows})

    return {
        "method": "python_docx",
        "payload_kind": "text",
        "payload": {"paragraphs": paragraphs, "tables": tables},
        "notes": ["DOCX tables are preserved as raw cells; table-to-series semantics are not inferred."],
    }


def _extract_pdf(path: Path, source: dict):
    binary = shutil.which("pdftotext")
    if not binary:
        raise RuntimeError("pdftotext is not available on this system.")
    locator = source.get("locator", {})
    command = [binary, "-layout"]
    page = locator.get("page")
    if page:
        command += ["-f", str(page), "-l", str(page)]
    command += [str(path), "-"]
    proc = subprocess.run(command, capture_output=True, text=True, timeout=30)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or "pdftotext failed")
    text = proc.stdout.strip()
    if not text:
        raise LookupError("PDF text extraction returned no text for the requested locator.")
    notes = []
    if locator.get("figure") is not None:
        notes.append(
            "The PDF locator names a figure, but this snapshot contains page text only; figure geometry/values require a dedicated figure/data resolver."
        )
    return {
        "method": "pdftotext",
        "payload_kind": "text",
        "payload": {"text": text},
        **({"notes": notes} if notes else {}),
    }


def _extract_asset(path: Path, source: dict):
    return {
        "method": "file_reference",
        "payload_kind": "asset",
        "payload": {
            "filename": path.name,
            "suffix": path.suffix.lower(),
            "locator": source.get("locator", {}),
        },
    }


def resolve_source(fixture: Path, source: dict, source_root: Path | None = None):
    path, candidates = resolve_source_path(fixture, source, source_root)
    if not path:
        raw_path = source.get("origin", {}).get("path")
        if not raw_path:
            return _blocked(
                source,
                "UNSUPPORTED_SOURCE_TYPE",
                "Source has no local origin.path. Connector/web/API/database resolution is not implemented by the local Source Adapter.",
            )
        return _blocked(
            source,
            "SOURCE_NOT_FOUND",
            "Source file was not found. Checked: " + ", ".join(str(candidate) for candidate in candidates),
        )

    try:
        if source["type"] == "workbook":
            extraction = _extract_workbook(path, source)
        elif source["type"] == "document" and path.suffix.lower() == ".docx":
            extraction = _extract_docx(path, source)
        elif source["type"] == "pdf":
            extraction = _extract_pdf(path, source)
        elif source["type"] in {"image", "presentation"}:
            extraction = _extract_asset(path, source)
        elif source["type"] == "manual":
            extraction = _extract_asset(path, source)
        else:
            return _blocked(
                source,
                "UNSUPPORTED_SOURCE_TYPE",
                f"Local Source Adapter does not implement source type={source['type']}.",
            )
    except LookupError as exc:
        return _blocked(source, "LOCATOR_NOT_FOUND", str(exc))
    except Exception as exc:
        return _blocked(source, "SOURCE_UNREADABLE", f"{type(exc).__name__}: {exc}")

    snapshot = {
        "schema_version": "0.1.0",
        "id": f"snapshot.{source['id']}.{_fingerprint(path)['sha256'][:12]}",
        "source_ref": source["id"],
        "source_type": source["type"],
        "status": "resolved",
        "path": str(path),
        "fingerprint": _fingerprint(path),
        "locator": source.get("locator", {}),
        "extraction": extraction,
        "trust": source["trust"],
        "rights": source.get("rights", {}),
    }
    errors = list(SNAPSHOT_VALIDATOR.iter_errors(snapshot))
    if errors:
        return _blocked(
            source,
            "SOURCE_UNREADABLE",
            "Source snapshot failed schema validation: " + "; ".join(error.message for error in errors),
        )
    return snapshot


def resolve_fixture(
    fixture: Path,
    source_refs: list[str] | None = None,
    source_root: Path | None = None,
):
    sources = {source["id"]: source for source in load(fixture / "sources.json")}
    if source_refs is None:
        selected = list(sources)
    else:
        selected = list(dict.fromkeys(source_refs))
    snapshots = []
    for source_ref in selected:
        source = sources.get(source_ref)
        if not source:
            snapshots.append({
                "schema_version": "0.1.0",
                "id": f"snapshot.{source_ref}",
                "source_ref": source_ref,
                "source_type": "manual",
                "status": "blocked",
                "locator": {},
                "trust": {"level": "low", "verified": False},
                "rights": {"usage": "unknown", "attribution_required": False},
                "blockers": [{"code": "SOURCE_NOT_FOUND", "message": "Source ref does not exist in sources.json."}],
            })
            continue
        snapshots.append(resolve_source(fixture, source, source_root))
    return snapshots


def resolution_plan_source_refs(fixture: Path):
    requests, diagnostics = build_resolution_plan(fixture)
    if diagnostics:
        return [], diagnostics
    refs = sorted({source_ref for request in requests for source_ref in request.get("source_refs", [])})
    return refs, []


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("fixture", nargs="?", default="fixtures/ceo-strategy")
    parser.add_argument("--source-root")
    parser.add_argument("--resolution-plan-only", action="store_true")
    args = parser.parse_args()

    fixture = Path(args.fixture)
    if not fixture.is_absolute():
        fixture = ROOT / fixture
    source_root = Path(args.source_root).expanduser().resolve() if args.source_root else None

    source_refs = None
    if args.resolution_plan_only:
        source_refs, diagnostics = resolution_plan_source_refs(fixture)
        if diagnostics:
            for diagnostic in diagnostics:
                print(json.dumps(diagnostic, ensure_ascii=False))
            return 1

    snapshots = resolve_fixture(fixture, source_refs, source_root)
    print(json.dumps(snapshots, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
