#!/usr/bin/env python3
from __future__ import annotations

import copy
import json
import subprocess
import tempfile
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from analyze_reference_deck import A, NS, analyze
from build_resolution_plan_v2 import build_fixture as build_resolution_plan
from build_template_execution_plan import build_execution_plan
from build_template_slide_catalog import build_catalog
from compile_deck import compile_fixture
from execute_template_clone_text import execute
from match_template_slides import match_deck
from select_expressions import ROOT
from validate_compiled_deck_promotion import _resolved_result


def _render_source(root: Path):
    fixture = ROOT / "fixtures" / "ceo-strategy"
    requests, diagnostics = build_resolution_plan(fixture)
    if diagnostics:
        raise RuntimeError(diagnostics)
    deck = compile_fixture(fixture, [_resolved_result(request) for request in requests])
    if deck["build_status"] != "render_ready":
        raise RuntimeError(deck["diagnostics"])
    compiled = root / "source.compiled.json"
    pptx = root / "source-template.pptx"
    compiled.write_text(json.dumps(deck, ensure_ascii=False, indent=2), encoding="utf-8")
    proc = subprocess.run(
        [
            "node",
            str(ROOT / "scripts" / "render_pptx.js"),
            str(compiled),
            str(fixture / "brand-pack.json"),
            str(pptx),
        ],
        capture_output=True,
        text=True,
        timeout=90,
    )
    if proc.returncode != 0 or not pptx.exists():
        raise RuntimeError(proc.stderr.strip() or proc.stdout.strip())
    return fixture, deck, pptx


def _text_targets(profile: dict):
    targets = [
        target for target in profile["slides"][0].get("editable_targets", [])
        if target.get("kind") == "text_shape" and target.get("box")
    ]
    headline = next((target for target in targets if target["box"]["y"] < 0.15 and target["box"]["w"] > 0.5), None)
    body = next((target for target in targets if 0.15 <= target["box"]["y"] < 0.8 and target["box"]["w"] > 0.5), None)
    if not headline or not body:
        raise RuntimeError(f"Could not identify generated headline/body targets: {targets}")
    return headline, body


def _review(profile: dict, slide: dict, headline: dict, body: dict):
    expression = slide["expression"]
    editable_ids = {headline["shape_id"], body["shape_id"]}
    static_targets = [
        {
            "shape_id": target["shape_id"],
            "expected_kind": target["kind"],
            "classification": "page_number",
            "approved_preserve": True,
        }
        for target in profile["slides"][0].get("editable_targets", [])
        if target.get("kind") == "text_shape" and target["shape_id"] not in editable_ids
    ]
    return {
        "schema_version": "0.1.0",
        "source_deck_sha256": profile["source"]["sha256"],
        "reviewer": {"id": "template-clone-regression-reviewer", "kind": "human"},
        "slides": [
            {
                "slide_order": 1,
                "status": "approved",
                "template_id": "tpl.ceo.exec-answer.text",
                "compatibility": {
                    "roles": [slide["role"]],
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
                        "max_text_chars": 160,
                        "source_target": {"shape_id": headline["shape_id"], "expected_kind": "text_shape"},
                    },
                    {
                        "id": "body",
                        "kind": "body",
                        "required": True,
                        "editable": True,
                        "max_text_chars": 500,
                        "source_target": {"shape_id": body["shape_id"], "expected_kind": "text_shape"},
                    },
                ],
                "capacity": {"max_total_text_chars": 700, "max_visual_items": 0},
                "preserved_static_targets": static_targets,
                "preservation": {
                    "preserve_master_layout": True,
                    "preserve_background": True,
                    "preserve_decorative_shapes": True,
                    "existing_media_policy": "forbid",
                },
            }
        ],
    }


def _slide_text(pptx: Path):
    with zipfile.ZipFile(pptx) as archive:
        root = ET.fromstring(archive.read("ppt/slides/slide1.xml"))
        return "\n".join(node.text or "" for node in root.findall(".//a:t", NS))


def validate_all():
    errors = []
    passed = 0
    total = 6
    with tempfile.TemporaryDirectory(prefix="ppt-skills-template-clone-") as tmp:
        root = Path(tmp)
        try:
            fixture, full_deck, source_pptx = _render_source(root)
        except Exception as exc:
            return [f"could not create real native template source: {exc}"], {"passed": 0, "total": total}

        profile = analyze(source_pptx)
        headline_target, body_target = _text_targets(profile)
        source_slide = copy.deepcopy(full_deck["slides"][0])
        original_claim = (source_slide.get("claim") or {}).get("text", "")
        new_claim = "TEMPLATE CLONE TEST — 新结论只应出现在克隆页"
        new_understand = "TEMPLATE CLONE TEST — 正文必须来自新的 Message Contract"
        new_do = "TEMPLATE CLONE TEST — 不得保留旧模板正文"
        source_slide["claim"]["text"] = new_claim
        contract_content = source_slide["internal_contract"]["contract"]["content"]
        contract_content["claim"]["text"] = new_claim
        contract_content["purpose"] = {
            "audience_should_understand": new_understand,
            "audience_should_do": new_do,
        }
        single_deck = copy.deepcopy(full_deck)
        single_deck["slides"] = [source_slide]

        review = _review(profile, source_slide, headline_target, body_target)
        catalog, catalog_errors = build_catalog(profile, review)
        if catalog_errors:
            return [f"real Template Catalog build failed: {catalog_errors}"], {"passed": passed, "total": total}
        passed += 1

        match_plan = match_deck(single_deck, catalog)
        if match_plan["summary"] != {"clone_fill": 1, "semantic_fallback": 0, "selection_required": 0}:
            errors.append(f"single reviewed text slide did not uniquely match: {match_plan['summary']}")
        else:
            passed += 1

        execution = build_execution_plan(single_deck, catalog, match_plan)
        if execution["summary"] != {"template_clone_text": 1, "semantic_fallback": 0, "selection_required": 0, "executor_blocked": 0}:
            errors.append(f"single reviewed text slide was not executable: {execution['summary']}")
        else:
            passed += 1

        output = root / "cloned-output.pptx"
        try:
            result = execute(execution, output)
        except Exception as exc:
            errors.append(f"text clone executor failed: {exc}")
            result = None
        if result and output.exists():
            out_profile = analyze(output)
            if out_profile["package"]["slides"] != 1 or out_profile["package"]["masters"] < 1 or out_profile["package"]["layouts"] < 1:
                errors.append(f"cloned package did not preserve one logical slide/master/layout: {out_profile['package']}")
            elif out_profile["slides"][0]["layout"] == "unknown":
                errors.append("cloned slide lost slide-layout relationship")
            else:
                passed += 1

            rendered_text = _slide_text(output)
            if new_claim not in rendered_text or new_understand not in rendered_text or new_do not in rendered_text:
                errors.append(f"cloned slide does not contain all new fill text: {rendered_text}")
            elif original_claim and original_claim in rendered_text:
                errors.append("old source claim leaked into cloned output slide")
            else:
                passed += 1

        mixed = copy.deepcopy(execution)
        mixed["slides"][0]["route"] = "semantic_fallback"
        mixed["slides"][0]["fills"] = []
        mixed["summary"] = {"template_clone_text": 0, "semantic_fallback": 1, "selection_required": 0, "executor_blocked": 0}
        try:
            execute(mixed, root / "should-not-render.pptx")
        except ValueError as exc:
            if "hybrid package merge is not implemented" not in str(exc):
                errors.append(f"mixed-route executor failed for wrong reason: {exc}")
            else:
                passed += 1
        else:
            errors.append("text clone executor should reject mixed/fallback plans")

    return errors, {"passed": passed, "total": total}


def main() -> int:
    errors, stats = validate_all()
    if errors:
        print(f"FAIL template text clone: {stats['passed']}/{stats['total']}")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"PASS template text clone: {stats['passed']}/{stats['total']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
