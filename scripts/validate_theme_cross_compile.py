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
from estimate_content_budget import estimate_fixture
from project_design import resolve_project_design
from select_expressions import ROOT, load, select_fixture
from validate_compiled_deck_promotion import _resolved_result


THEMES = ["business_blue_v1", "government_red_v1", "technology_green_v1"]


def _prepare_fixture(source: Path, target: Path, brand: dict):
    shutil.copytree(source, target)
    deck = load(target / "deck-brief.json")
    deck["brand"] = {"pack_ref": brand["id"], "family": brand["family"]}
    (target / "deck-brief.json").write_text(
        json.dumps(deck, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    for local_design_file in (target / "brand-pack.json", target / "deck-lock.json"):
        if local_design_file.exists():
            local_design_file.unlink()
    design = resolve_project_design(target)
    if design["status"] != "resolved":
        return None, design["errors"]
    if design["brand_source"] != "catalog" or design["lock_source"] != "compiled":
        return None, [
            f"catalog-only fixture resolved unexpected design sources brand={design['brand_source']} lock={design['lock_source']}"
        ]
    return design["deck_lock"], []


def validate_all():
    errors = []
    source = ROOT / "fixtures" / "ceo-strategy"
    stats = {"themes": len(THEMES), "rendered": 0, "slides": 0, "content_budget_failures": 0, "catalog_only": 0}
    composition_signatures = {}
    lock_signatures = {}

    with tempfile.TemporaryDirectory(prefix="ppt-skills-theme-cross-") as tmp:
        root = Path(tmp)
        for theme in THEMES:
            brand = load(ROOT / "catalog" / "brand-packs" / f"{theme}.json")
            fixture = root / theme
            lock, prep_errors = _prepare_fixture(source, fixture, brand)
            if prep_errors:
                errors.extend(f"{theme}: {message}" for message in prep_errors)
                continue

            reports, budget_errors = estimate_fixture(fixture)
            if budget_errors:
                errors.extend(f"{theme}: content budget error: {message}" for message in budget_errors)
            failing = [report["slide_id"] for report in reports if report.get("status") == "fail"]
            if failing:
                stats["content_budget_failures"] += len(failing)
                errors.append(f"{theme}: content budget fail slides={failing}")

            selections = select_fixture(fixture)
            bad_selection = [item for item in selections if "diagnostic" in item]
            if bad_selection:
                errors.append(f"{theme}: expression selection diagnostics={bad_selection}")
                continue
            composition_signatures[theme] = tuple(
                (item["slide_id"], item["expression_id"], item["composition_family"])
                for item in selections
            )
            lock_signatures[theme] = (
                lock["design_language"]["family"],
                lock["composition"]["asymmetry"],
                lock["composition"]["whitespace"],
                tuple(lock["composition"].get("preferred_families", [])),
                lock["typography"]["body_density"],
            )

            requests, request_diags = build_resolution_plan(fixture)
            if request_diags:
                errors.append(f"{theme}: resolution plan diagnostics={request_diags}")
                continue
            results = [_resolved_result(request) for request in requests]
            deck = compile_fixture(fixture, results)
            if deck["build_status"] != "render_ready":
                errors.append(
                    f"{theme}: compiled deck expected render_ready, got={deck['build_status']} diagnostics={deck['diagnostics']}"
                )
                continue

            compiled_path = root / f"{theme}.compiled.json"
            pptx_path = root / f"{theme}.pptx"
            compiled_path.write_text(json.dumps(deck, ensure_ascii=False, indent=2), encoding="utf-8")
            proc = subprocess.run(
                [
                    "node",
                    str(ROOT / "scripts" / "render_pptx.js"),
                    str(compiled_path),
                    str(ROOT / "catalog" / "brand-packs" / f"{theme}.json"),
                    str(pptx_path),
                ],
                capture_output=True,
                text=True,
                timeout=90,
            )
            if proc.returncode != 0:
                errors.append(
                    f"{theme}: native PPTX renderer failed: "
                    + (proc.stderr.strip() or proc.stdout.strip())
                )
                continue
            if not pptx_path.exists() or pptx_path.stat().st_size < 10000:
                errors.append(f"{theme}: native PPTX missing or too small")
                continue
            try:
                with zipfile.ZipFile(pptx_path) as archive:
                    bad = archive.testzip()
                    slides = [
                        name for name in archive.namelist()
                        if name.startswith("ppt/slides/slide") and name.endswith(".xml")
                    ]
                    if bad:
                        errors.append(f"{theme}: PPTX ZIP CRC failed at {bad}")
                    if len(slides) != 10:
                        errors.append(f"{theme}: expected 10 slide parts, got={len(slides)}")
            except zipfile.BadZipFile as exc:
                errors.append(f"{theme}: invalid PPTX ZIP: {exc}")
                continue

            stats["rendered"] += 1
            stats["slides"] += len(deck["slides"])
            stats["catalog_only"] += 1

    if len(set(lock_signatures.values())) != len(THEMES):
        errors.append("theme Deck Locks are not materially distinct after compilation")
    if len(set(composition_signatures.values())) == 1:
        errors.append(
            "all three themes produced identical expression/composition signatures; theme change did not influence visual planning"
        )

    stats["distinct_lock_signatures"] = len(set(lock_signatures.values()))
    stats["distinct_composition_signatures"] = len(set(composition_signatures.values()))
    return errors, stats


def main() -> int:
    errors, stats = validate_all()
    if errors:
        print(f"FAIL theme cross-compile: {stats}")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"PASS theme cross-compile: {stats}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
