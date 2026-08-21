#!/usr/bin/env python3
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

from build_resolution_plan_v2 import build_fixture as build_resolution_plan
from compile_deck import compile_fixture
from run_resolution import run_fixture
from select_expressions import ROOT, load
from source_resolver import resolve_fixture as resolve_sources
from validate_end_to_end_product_launch import _create_asset, _create_workbook, _mapping_for


def validate_all():
    errors = []
    fixture = ROOT / "fixtures" / "product-launch"
    requests, diagnostics = build_resolution_plan(fixture)
    if diagnostics:
        return [f"product-launch resolution plan diagnostics: {diagnostics}"], {"pptx": 0}
    sources = {source["id"]: source for source in load(fixture / "sources.json")}

    with tempfile.TemporaryDirectory(prefix="ppt-skills-native-") as tmp:
        root = Path(tmp)
        source_root = root / "sources"
        mapping_dir = root / "mappings"
        output = root / "product-launch.pptx"
        compiled_json = root / "compiled.json"
        mapping_dir.mkdir(parents=True)

        used_source_refs = sorted(
            {source_ref for request in requests for source_ref in request.get("source_refs", [])}
        )
        for source_ref in used_source_refs:
            source = sources.get(source_ref)
            if not source:
                errors.append(f"unknown source={source_ref}")
                continue
            raw_path = source.get("origin", {}).get("path")
            if not raw_path:
                errors.append(f"source={source_ref} has no origin.path")
                continue
            target = source_root / raw_path
            if source["type"] == "workbook":
                _create_workbook(target, source)
            elif source["type"] == "image":
                _create_asset(target)
            else:
                errors.append(
                    f"native product-launch regression cannot deterministically create source={source_ref} type={source['type']}"
                )
        if errors:
            return errors, {"pptx": 0}

        snapshots = resolve_sources(fixture, used_source_refs, source_root)
        blocked = [snapshot for snapshot in snapshots if snapshot.get("status") != "resolved"]
        if blocked:
            return [f"test source snapshots blocked: {blocked}"], {"pptx": 0}
        snapshots_by_ref = {snapshot["source_ref"]: snapshot for snapshot in snapshots}

        for request in requests:
            if request["resolver"] != "data":
                continue
            workbook_refs = [
                ref for ref in request["source_refs"]
                if sources.get(ref, {}).get("type") == "workbook"
            ]
            if not workbook_refs:
                errors.append(f"data request={request['id']} has no workbook source")
                continue
            source_ref = workbook_refs[0]
            mapping = _mapping_for(request, sources[source_ref], snapshots_by_ref[source_ref])
            (mapping_dir / f"{request['id']}.json").write_text(
                json.dumps(mapping, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        if errors:
            return errors, {"pptx": 0}

        run = run_fixture(fixture, source_root=source_root, mapping_dir=mapping_dir)
        if run["diagnostics"] or run["status"] != "resolved":
            return [f"resolution runner did not resolve native test: {run}"], {"pptx": 0}

        deck = compile_fixture(fixture, run["results"])
        if deck["build_status"] != "render_ready":
            return [
                f"compiled native test deck not render_ready: status={deck['build_status']} diagnostics={deck['diagnostics']}"
            ], {"pptx": 0}
        compiled_json.write_text(json.dumps(deck, ensure_ascii=False, indent=2), encoding="utf-8")

        proc = subprocess.run(
            [
                "node",
                str(ROOT / "scripts" / "render_pptx.js"),
                str(compiled_json),
                str(fixture / "brand-pack.json"),
                str(output),
            ],
            capture_output=True,
            text=True,
            timeout=90,
        )
        if proc.returncode != 0:
            return [
                "Native renderer failed: " + (proc.stderr.strip() or proc.stdout.strip())
            ], {"pptx": 0}
        if not output.exists() or output.stat().st_size < 10000:
            errors.append(
                f"native renderer output missing/too small: exists={output.exists()} size={output.stat().st_size if output.exists() else 0}"
            )
            return errors, {"pptx": 0}

        try:
            with zipfile.ZipFile(output) as archive:
                bad = archive.testzip()
                if bad:
                    errors.append(f"PPTX ZIP CRC failed at {bad}")
                names = set(archive.namelist())
                required = {
                    "[Content_Types].xml",
                    "ppt/presentation.xml",
                    "ppt/slides/slide1.xml",
                    "ppt/slides/slide10.xml",
                }
                missing = required - names
                if missing:
                    errors.append(f"PPTX missing required package parts: {sorted(missing)}")
                slide_parts = sorted(
                    name for name in names
                    if name.startswith("ppt/slides/slide") and name.endswith(".xml")
                )
                if len(slide_parts) != 10:
                    errors.append(f"PPTX slide part count expected=10 actual={len(slide_parts)}")
        except zipfile.BadZipFile as exc:
            errors.append(f"PPTX is not a valid ZIP package: {exc}")

        office_check = "not_available"
        office = shutil.which("libreoffice") or shutil.which("soffice")
        if office and not errors:
            pdf_dir = root / "office-check"
            pdf_dir.mkdir()
            proc = subprocess.run(
                [office, "--headless", "--convert-to", "pdf", "--outdir", str(pdf_dir), str(output)],
                capture_output=True,
                text=True,
                timeout=90,
            )
            converted = pdf_dir / "product-launch.pdf"
            if proc.returncode != 0 or not converted.exists() or converted.stat().st_size == 0:
                errors.append(
                    "LibreOffice could not open/convert generated PPTX: "
                    + (proc.stderr.strip() or proc.stdout.strip())
                )
                office_check = "failed"
            else:
                office_check = "passed"

        return errors, {
            "pptx": 1,
            "slides": 10,
            "size_bytes": output.stat().st_size,
            "office_check": office_check,
            "resolution_results": len(run["results"]),
        }


def main() -> int:
    errors, stats = validate_all()
    if errors:
        print(f"FAIL native PPTX renderer: {stats}")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"PASS native PPTX renderer: {stats}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
