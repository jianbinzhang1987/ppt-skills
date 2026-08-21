#!/usr/bin/env python3
from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path

from build_resolution_plan_v2 import build_fixture as build_resolution_plan
from compile_deck import compile_fixture
from rendered_output_qa import qa_pptx
from run_resolution import run_fixture
from select_expressions import ROOT, load
from source_resolver import resolve_fixture as resolve_sources
from validate_end_to_end_product_launch import _create_asset, _create_workbook, _mapping_for


def validate_all():
    errors = []
    fixture = ROOT / "fixtures" / "product-launch"
    requests, diagnostics = build_resolution_plan(fixture)
    if diagnostics:
        return [f"resolution plan diagnostics: {diagnostics}"], {"status": "failed"}
    sources = {source["id"]: source for source in load(fixture / "sources.json")}

    with tempfile.TemporaryDirectory(prefix="ppt-skills-rendered-qa-test-") as tmp:
        root = Path(tmp)
        source_root = root / "sources"
        mapping_dir = root / "mappings"
        mapping_dir.mkdir(parents=True)
        compiled_path = root / "compiled.json"
        pptx_path = root / "product-launch.pptx"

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
                errors.append(f"unsupported deterministic test source type={source['type']}")
        if errors:
            return errors, {"status": "failed"}

        snapshots = resolve_sources(fixture, used_source_refs, source_root)
        snapshots_by_ref = {snapshot["source_ref"]: snapshot for snapshot in snapshots}
        if any(snapshot.get("status") != "resolved" for snapshot in snapshots):
            return [f"test source snapshot blocked: {snapshots}"], {"status": "failed"}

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
            return errors, {"status": "failed"}

        resolution = run_fixture(
            fixture,
            source_root=source_root,
            mapping_dir=mapping_dir,
        )
        if resolution["status"] != "resolved" or resolution["diagnostics"]:
            return [f"resolution runner failed: {resolution}"], {"status": "failed"}

        deck = compile_fixture(fixture, resolution["results"])
        if deck["build_status"] != "render_ready":
            return [f"compiled deck not render_ready: {deck['diagnostics']}"], {"status": "failed"}
        compiled_path.write_text(json.dumps(deck, ensure_ascii=False, indent=2), encoding="utf-8")

        proc = subprocess.run(
            [
                "node",
                str(ROOT / "scripts" / "render_pptx.js"),
                str(compiled_path),
                str(fixture / "brand-pack.json"),
                str(pptx_path),
            ],
            capture_output=True,
            text=True,
            timeout=90,
        )
        if proc.returncode != 0 or not pptx_path.exists():
            return [
                "native PPTX renderer failed before rendered-output QA: "
                + (proc.stderr.strip() or proc.stdout.strip())
            ], {"status": "failed"}

        report = qa_pptx(pptx_path, compiled_path)
        if report["status"] == "failed":
            errors.extend(report["errors"])
        elif report["status"] != "environment_blocked" and len(report["slides"]) != 10:
            errors.append(
                f"rendered-output QA expected 10 rasterized slides, got={len(report['slides'])}"
            )

        return errors, {
            "status": report["status"],
            "slides": len(report["slides"]),
            "warnings": len(report["warnings"]),
            "environment_missing": report["environment"].get("missing", []),
        }


def main() -> int:
    errors, stats = validate_all()
    if errors:
        print(f"FAIL rendered-output QA: {stats}")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"PASS rendered-output QA: {stats}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
