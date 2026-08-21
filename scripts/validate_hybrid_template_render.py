#!/usr/bin/env python3
from __future__ import annotations

import copy
import json
import subprocess
import tempfile
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from analyze_reference_deck import NS, analyze
from build_resolution_plan_v2 import build_fixture as build_resolution_plan
from build_template_execution_plan import build_execution_plan
from build_template_slide_catalog import build_catalog
from compile_deck import compile_fixture
from match_template_slides import match_deck
from render_hybrid_template_pptx import render_hybrid
from select_expressions import ROOT
from validate_compiled_deck_promotion import _resolved_result
from validate_native_pptx_all import _materialize_asset_result


def _compile_fixture(fixture: Path, root: Path, asset_prefix: str):
    requests, diagnostics = build_resolution_plan(fixture)
    if diagnostics:
        raise RuntimeError(diagnostics)
    results = []
    asset_index = 0
    for request in requests:
        result = _resolved_result(request)
        if request["request_type"] == "asset_binding":
            asset_index += 1
            result = _materialize_asset_result(result, root, f"{asset_prefix}-{asset_index}")
        results.append(result)
    deck = compile_fixture(fixture, results)
    if deck["build_status"] != "render_ready":
        raise RuntimeError(deck["diagnostics"])
    return deck


def _render_native(deck: dict, fixture: Path, output: Path, root: Path):
    compiled = root / (output.stem + ".json")
    compiled.write_text(json.dumps(deck, ensure_ascii=False, indent=2), encoding="utf-8")
    proc = subprocess.run(
        [
            "node",
            str(ROOT / "scripts" / "render_pptx.js"),
            str(compiled),
            str(fixture / "brand-pack.json"),
            str(output),
        ],
        capture_output=True,
        text=True,
        timeout=90,
    )
    if proc.returncode != 0 or not output.exists():
        raise RuntimeError(proc.stderr.strip() or proc.stdout.strip())


def _text_targets(profile: dict):
    targets = [
        target for target in profile["slides"][0].get("editable_targets", [])
        if target.get("kind") == "text_shape" and target.get("box")
    ]
    headline = next((target for target in targets if target["box"]["y"] < 0.15 and target["box"]["w"] > 0.5), None)
    body = next((target for target in targets if 0.15 <= target["box"]["y"] < 0.8 and target["box"]["w"] > 0.5), None)
    if not headline or not body:
        raise RuntimeError(f"Could not identify source template headline/body: {targets}")
    return headline, body, targets


def _review(profile: dict, target_slide: dict, headline: dict, body: dict, targets: list[dict]):
    editable_ids = {headline["shape_id"], body["shape_id"]}
    static = [
        {
            "shape_id": target["shape_id"],
            "expected_kind": target["kind"],
            "classification": "page_number",
            "approved_preserve": True,
        }
        for target in targets
        if target["shape_id"] not in editable_ids
    ]
    expression = target_slide["expression"]
    return {
        "schema_version": "0.1.0",
        "source_deck_sha256": profile["source"]["sha256"],
        "reviewer": {"id": "hybrid-regression-reviewer", "kind": "human"},
        "slides": [
            {
                "slide_order": 1,
                "status": "approved",
                "template_id": "tpl.hybrid.light-opener",
                "compatibility": {
                    "roles": [target_slide["role"]],
                    "expression_ids": [expression["id"]],
                    "expression_families": [expression["family"]],
                    "composition_families": [expression["composition_family"]],
                    "densities": [expression["estimated_density"]],
                    "capabilities": ["text"],
                },
                "slots": [
                    {
                        "id": "headline",
                        "kind": "headline",
                        "required": True,
                        "editable": True,
                        "max_text_chars": 180,
                        "source_target": {"shape_id": headline["shape_id"], "expected_kind": "text_shape"},
                    },
                    {
                        "id": "body-clear",
                        "kind": "body",
                        "required": False,
                        "editable": True,
                        "max_text_chars": 500,
                        "source_target": {"shape_id": body["shape_id"], "expected_kind": "text_shape"},
                    },
                ],
                "capacity": {"max_total_text_chars": 700, "max_visual_items": 0},
                "preserved_static_targets": static,
                "preservation": {
                    "preserve_master_layout": True,
                    "preserve_background": True,
                    "preserve_decorative_shapes": True,
                    "existing_media_policy": "forbid",
                },
            }
        ],
    }


def _slide_text(archive: zipfile.ZipFile, slide_part: str):
    root = ET.fromstring(archive.read(slide_part))
    return "\n".join(node.text or "" for node in root.findall(".//a:t", NS))


def validate_all():
    errors = []
    passed = 0
    total = 7
    with tempfile.TemporaryDirectory(prefix="ppt-skills-hybrid-template-") as tmp:
        root = Path(tmp)
        source_fixture = ROOT / "fixtures" / "ceo-strategy"
        semantic_fixture = ROOT / "fixtures" / "product-launch"
        try:
            source_deck = _compile_fixture(source_fixture, root, "source")
            semantic_deck = _compile_fixture(semantic_fixture, root, "semantic")
            source_pptx = root / "light-template.pptx"
            semantic_pptx = root / "dark-semantic.pptx"
            _render_native(source_deck, source_fixture, source_pptx, root)
            _render_native(semantic_deck, semantic_fixture, semantic_pptx, root)
        except Exception as exc:
            return [f"could not prepare real hybrid inputs: {exc}"], {"passed": 0, "total": total}

        profile = analyze(source_pptx)
        headline, body, targets = _text_targets(profile)
        review = _review(profile, semantic_deck["slides"][0], headline, body, targets)
        catalog, catalog_errors = build_catalog(profile, review)
        if catalog_errors:
            return [f"hybrid Template Catalog failed: {catalog_errors}"], {"passed": passed, "total": total}
        passed += 1

        match_plan = match_deck(semantic_deck, catalog)
        if match_plan["summary"] != {"clone_fill": 1, "semantic_fallback": 9, "selection_required": 0}:
            errors.append(f"hybrid matcher expected 1 clone + 9 fallback: {match_plan['summary']}")
        else:
            passed += 1

        execution = build_execution_plan(semantic_deck, catalog, match_plan)
        if execution["summary"] != {"template_clone_text": 1, "semantic_fallback": 9, "selection_required": 0, "executor_blocked": 0}:
            errors.append(f"hybrid execution plan mismatch: {execution['summary']}")
        else:
            passed += 1

        output = root / "hybrid-output.pptx"
        try:
            result = render_hybrid(semantic_pptx, execution, output)
        except Exception as exc:
            errors.append(f"hybrid renderer failed: {exc}")
            result = None

        if result and output.exists():
            out_profile = analyze(output)
            if out_profile["package"]["slides"] != 10:
                errors.append(f"hybrid logical slide count expected=10 got={out_profile['package']['slides']}")
            elif out_profile["package"]["masters"] < 2:
                errors.append(f"hybrid output did not register imported template master: {out_profile['package']}")
            else:
                passed += 1

            first_layout = out_profile["slides"][0]["layout"]
            second_layout = out_profile["slides"][1]["layout"]
            if "tpl_" not in first_layout or "tpl_" in second_layout:
                errors.append(
                    f"hybrid layout routing incorrect first={first_layout} second={second_layout}"
                )
            else:
                passed += 1

            with zipfile.ZipFile(output) as archive:
                bad = archive.testzip()
                slide_parts = [
                    name for name in archive.namelist()
                    if name.startswith("ppt/slides/slide") and name.endswith(".xml")
                ]
                if bad or len(slide_parts) != 10:
                    errors.append(f"hybrid package invalid CRC={bad} slide_parts={len(slide_parts)}")
                else:
                    passed += 1
                first_text = _slide_text(archive, "ppt/slides/slide1.xml")
                second_text = _slide_text(archive, "ppt/slides/slide2.xml")
                semantic_claim_1 = semantic_deck["slides"][0]["claim"]["text"]
                semantic_claim_2 = semantic_deck["slides"][1]["claim"]["text"]
                old_source_body = source_deck["slides"][0]["internal_contract"]["contract"]["content"]["purpose"]["audience_should_understand"]
                if semantic_claim_1 not in first_text or old_source_body in first_text or semantic_claim_2 not in second_text:
                    errors.append(
                        "hybrid slide content routing failed: template fill/new semantic fallback content not preserved safely"
                    )
                else:
                    passed += 1

        blocked = copy.deepcopy(execution)
        blocked["slides"][0]["route"] = "selection_required"
        blocked["summary"] = {"template_clone_text": 0, "semantic_fallback": 9, "selection_required": 1, "executor_blocked": 0}
        try:
            render_hybrid(semantic_pptx, blocked, root / "blocked-output.pptx")
        except ValueError as exc:
            if "selection_required" not in str(exc):
                errors.append(f"hybrid selection block failed for wrong reason: {exc}")
        else:
            errors.append("hybrid renderer should reject unresolved template selection")

    return errors, {"passed": passed, "total": total}


def main() -> int:
    errors, stats = validate_all()
    if errors:
        print(f"FAIL hybrid template render: {stats['passed']}/{stats['total']}")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"PASS hybrid template render: {stats['passed']}/{stats['total']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
