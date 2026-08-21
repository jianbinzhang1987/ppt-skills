#!/usr/bin/env python3
from __future__ import annotations

from build_template_execution_plan import build_execution_plan
from build_template_slide_catalog import build_catalog
from compile_deck import compile_fixture
from match_template_slides import match_deck
from select_expressions import ROOT
from validate_compiled_deck_promotion import _resolved_result
from build_resolution_plan_v2 import build_fixture as build_resolution_plan


def _profile():
    slides = []
    for order in range(1, 7):
        primary_kind = "chart" if order in {2, 3, 4} else "text_shape"
        slides.append({
            "order": order,
            "layout": "ppt/slideLayouts/slideLayout1.xml",
            "shape_count": 5,
            "text_chars": 80,
            "picture_count": 0,
            "chart_count": 1 if order in {2, 3, 4} else 0,
            "table_count": 0,
            "connector_count": 0,
            "geometry_signature": f"geom-{order}",
            "density": "medium",
            "explicit_fonts": ["Arial"],
            "font_sizes": [18.0, 28.0],
            "colors": ["17324D"],
            "background_color": "FFFFFF",
            "occupied_area_estimate": 0.45,
            "editable_targets": [
                {"shape_id": order * 10 + 1, "name": "Title", "kind": "text_shape", "has_text": True, "box": {"x": 0.08, "y": 0.08, "w": 0.84, "h": 0.12}},
                {"shape_id": order * 10 + 2, "name": "Primary", "kind": primary_kind, "has_text": primary_kind == "text_shape", "box": {"x": 0.08, "y": 0.25, "w": 0.84, "h": 0.58}},
            ],
        })
    return {
        "schema_version": "0.1.0",
        "source": {"path": "/tmp/reviewed-template.pptx", "sha256": "a" * 64, "size_bytes": 10000},
        "slide_size": {"cx": 12192000, "cy": 6858000, "aspect_ratio": 1.777778},
        "package": {"slides": 6, "masters": 1, "layouts": 1, "themes": 1, "media": 0, "charts": 3},
        "theme": {"major_font": "Arial", "minor_font": "Arial", "colors": {"accent1": "17324D"}},
        "observed": {
            "fonts": [{"value": "Arial", "count": 10}],
            "font_sizes": [{"value": 18.0, "count": 10}],
            "colors": [{"value": "17324D", "count": 10}],
            "background_colors": [{"value": "FFFFFF", "count": 6}],
            "layout_usage": [{"value": "ppt/slideLayouts/slideLayout1.xml", "count": 6}],
            "geometry_signatures": [{"value": "geom-1", "count": 1}],
        },
        "slides": slides,
        "rhythm": {
            "layout_diversity": 0.2,
            "geometry_diversity": 1.0,
            "picture_frequency": 0.0,
            "chart_frequency": 0.5,
            "average_shapes": 5.0,
            "average_text_chars": 80.0,
        },
        "confidence": {"theme": "high", "typography": "high", "color": "high", "layout": "high"},
    }


def _approved(order, template_id, *, roles, expression_ids, family, composition, densities, capabilities, max_chars=500, headline=120):
    primary_target_kind = "chart" if capabilities[0] == "chart" else "text_shape"
    return {
        "slide_order": order,
        "status": "approved",
        "template_id": template_id,
        "compatibility": {
            "roles": roles,
            "expression_ids": expression_ids,
            "expression_families": [family],
            "composition_families": [composition],
            "densities": densities,
            "capabilities": capabilities,
        },
        "slots": [
            {"id": "headline", "kind": "headline", "required": True, "editable": True, "max_text_chars": headline, "source_target": {"shape_id": order * 10 + 1, "expected_kind": "text_shape"}},
            {"id": "primary", "kind": capabilities[0] if capabilities[0] != "text" else "body", "required": True, "editable": True, "max_text_chars": max_chars, "source_target": {"shape_id": order * 10 + 2, "expected_kind": primary_target_kind}},
        ],
        "capacity": {"max_total_text_chars": max_chars, "max_visual_items": 1},
        "preserved_static_targets": [],
        "preservation": {
            "preserve_master_layout": True,
            "preserve_background": True,
            "preserve_decorative_shapes": True,
        },
    }


def _review():
    return {
        "schema_version": "0.1.0",
        "source_deck_sha256": "a" * 64,
        "reviewer": {"id": "template-reviewer-01", "kind": "human"},
        "slides": [
            _approved(1, "tpl.exec-answer", roles=["orient"], expression_ids=["executive-answer"], family="decision_summary", composition="center_stage", densities=["low"], capabilities=["text"]),
            _approved(2, "tpl.trend", roles=["evidence"], expression_ids=["trend-chart"], family="chart", composition="dominant_visual", densities=["medium", "high"], capabilities=["chart"]),
            _approved(3, "tpl.forecast-a", roles=["evidence"], expression_ids=["forecast-chart"], family="chart", composition="asymmetric_split", densities=["medium"], capabilities=["chart"]),
            _approved(4, "tpl.forecast-b", roles=["evidence"], expression_ids=["forecast-chart"], family="chart", composition="asymmetric_split", densities=["medium"], capabilities=["chart"]),
            _approved(5, "tpl.decision-too-small", roles=["decide"], expression_ids=["decision-ask"], family="decision_summary", composition="center_stage", densities=["low"], capabilities=["text"], max_chars=8, headline=5),
            {"slide_order": 6, "status": "rejected", "template_id": "tpl.rejected"},
        ],
    }


def validate_all():
    errors = []
    passed = 0
    total = 8
    profile = _profile()
    review = _review()

    catalog, catalog_errors = build_catalog(profile, review)
    if catalog_errors:
        errors.append(f"valid reviewed template catalog failed: {catalog_errors}")
        return errors, {"passed": passed, "total": total}
    if len(catalog["templates"]) != 5 or any(t["id"] == "tpl.rejected" for t in catalog["templates"]):
        errors.append("rejected template entered reviewed Template Catalog")
    else:
        passed += 1

    fixture = ROOT / "fixtures" / "ceo-strategy"
    requests, diagnostics = build_resolution_plan(fixture)
    if diagnostics:
        errors.append(f"CEO fixture resolution diagnostics prevent template matcher test: {diagnostics}")
        return errors, {"passed": passed, "total": total}
    deck = compile_fixture(fixture, [_resolved_result(request) for request in requests])
    if deck["build_status"] != "render_ready":
        errors.append(f"CEO fixture did not become render_ready: {deck['diagnostics']}")
        return errors, {"passed": passed, "total": total}

    plan = match_deck(deck, catalog)
    by_slide = {row["slide_id"]: row for row in plan["slides"]}
    if by_slide["s01"]["status"] != "clone_fill" or by_slide["s01"].get("selected_template_id") != "tpl.exec-answer":
        errors.append(f"s01 expected unique clone_fill: {by_slide['s01']}")
    else:
        passed += 1
    if by_slide["s02"]["status"] != "clone_fill" or by_slide["s02"].get("selected_template_id") != "tpl.trend":
        errors.append(f"s02 expected chart clone_fill: {by_slide['s02']}")
    else:
        passed += 1
    if by_slide["s03"]["status"] != "selection_required" or len([c for c in by_slide["s03"]["candidates"] if c["score"] == by_slide["s03"]["candidates"][0]["score"]]) != 2:
        errors.append(f"s03 expected deterministic tie requiring selection: {by_slide['s03']}")
    else:
        passed += 1
    if by_slide["s10"]["status"] != "semantic_fallback":
        errors.append(f"s10 capacity-limited template should fallback: {by_slide['s10']}")
    else:
        passed += 1

    execution = build_execution_plan(deck, catalog, plan)
    execution_by_slide = {row["slide_id"]: row for row in execution["slides"]}
    if execution_by_slide["s01"]["route"] != "template_clone_text" or len(execution_by_slide["s01"]["fills"]) < 1:
        errors.append(f"s01 text template should be executable: {execution_by_slide['s01']}")
    else:
        passed += 1
    if execution_by_slide["s02"]["route"] != "executor_blocked" or not any("capability=chart" in reason for reason in execution_by_slide["s02"]["reasons"]):
        errors.append(f"s02 chart clone must remain blocked by text-only executor: {execution_by_slide['s02']}")
    else:
        passed += 1

    bad_review = _review()
    bad_review["source_deck_sha256"] = "b" * 64
    bad_catalog, bad_errors = build_catalog(profile, bad_review)
    if bad_catalog is not None or not any("does not match" in message for message in bad_errors):
        errors.append(f"source hash mismatch was not rejected: catalog={bad_catalog} errors={bad_errors}")
    else:
        passed += 1

    return errors, {"passed": passed, "total": total, "templates": len(catalog["templates"]), "match_summary": plan["summary"], "execution_summary": execution["summary"]}


def main() -> int:
    errors, stats = validate_all()
    if errors:
        print(f"FAIL template matching: {stats}")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"PASS template matching: {stats}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
