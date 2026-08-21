#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import math
import unicodedata
from pathlib import Path

from jsonschema import Draft202012Validator

from compile_charts import compile_fixture as compile_charts
from compile_diagrams import compile_fixture as compile_diagrams
from compile_frameworks import compile_fixture as compile_frameworks
from compile_matrices import compile_fixture as compile_matrices
from compile_messages import compile_fixture as compile_messages
from compile_metrics import compile_fixture as compile_metrics
from compile_region_layouts import compile_fixture as compile_regions
from compile_timelines import compile_fixture as compile_timelines
from render_readiness import readiness_for_fixture
from project_design import resolve_project_design
from select_expressions import ROOT, load, select_fixture


CANVAS_W = 1280.0
CANVAS_H = 720.0
PT_TO_PX = 96.0 / 72.0
LINE_HEIGHT = 1.22


def text_units(text: str) -> float:
    total = 0.0
    for ch in text or "":
        if ch.isspace():
            total += 0.25
        elif unicodedata.east_asian_width(ch) in {"W", "F"}:
            total += 1.0
        elif ch.isalnum():
            total += 0.55
        else:
            total += 0.4
    return round(total, 2)


def semantic_check(target, text, budget, ref=None):
    units = text_units(text)
    ratio = units / budget if budget else 9
    status = "pass" if ratio <= 1 else "warning" if ratio <= 1.18 else "fail"
    row = {
        "target": target,
        "mode": "semantic",
        "units": units,
        "budget": float(budget),
        "status": status,
    }
    if ref:
        row["text_ref"] = ref
    if status != "pass":
        row["notes"] = f"content is {ratio:.2f}x semantic budget; do not silently shrink font"
    return row


def geometry_check(target, text, box, font_size_pt, *, max_lines=None, ref=None):
    units = text_units(text)
    width_px = max(1.0, box["w"] * CANVAS_W)
    height_px = max(1.0, box["h"] * CANVAS_H)
    em_px = max(1.0, font_size_pt * PT_TO_PX)
    units_per_line = max(0.5, width_px / em_px)
    vertical_lines = max(0, math.floor(height_px / (em_px * LINE_HEIGHT)))
    allowed_lines = vertical_lines if max_lines is None else min(vertical_lines, max_lines)
    estimated_lines = 0 if units == 0 else math.ceil(units / units_per_line)
    capacity = max(0.01, units_per_line * max(0, allowed_lines))
    ratio = units / capacity if capacity else 99

    if allowed_lines <= 0 or estimated_lines > allowed_lines or ratio > 1.0:
        status = "fail"
    elif ratio > 0.86:
        status = "warning"
    else:
        status = "pass"

    row = {
        "target": target,
        "mode": "geometry",
        "units": units,
        "budget": round(capacity, 2),
        "status": status,
        "font_size_pt": float(font_size_pt),
        "estimated_lines": estimated_lines,
        "max_lines": allowed_lines,
        "box": {k: round(float(box[k]), 6) for k in ("x", "y", "w", "h")},
    }
    if ref:
        row["text_ref"] = ref
    if status != "pass":
        row["notes"] = (
            f"estimated {estimated_lines} line(s) at >= {font_size_pt:g}pt, "
            f"region permits {allowed_lines}; reflow/rewrite instead of font shrinking"
        )
    return row


def _map_local(local, parent):
    return {
        "x": parent["x"] + local["x"] * parent["w"],
        "y": parent["y"] + local["y"] * parent["h"],
        "w": local["w"] * parent["w"],
        "h": local["h"] * parent["h"],
    }


def _subbox_vertical(box, index, count, *, gap=0.02):
    count = max(1, count)
    total_gap = gap * max(0, count - 1)
    h = max(0.001, (box["h"] - total_gap) / count)
    return {
        "x": box["x"],
        "y": box["y"] + index * (h + gap),
        "w": box["w"],
        "h": h,
    }


def _contract_map(compiler, fixture):
    contracts, _ = compiler(fixture)
    return {contract["slide_id"]: contract for contract in contracts}


def estimate_fixture(fixture: Path):
    slides = {x["id"]: x for x in load(fixture / "slides.json")}
    design = resolve_project_design(fixture)
    if design["status"] != "resolved":
        return [], ["project design resolution failed: " + "; ".join(design["errors"])]
    brand = design["brand"]
    lock = design["deck_lock"]
    selections = {x["slide_id"]: x for x in select_fixture(fixture)}
    readiness = {x["slide_id"]: x for x in readiness_for_fixture(fixture)[0]}

    region_contracts, _ = compile_regions(fixture)
    regions = {x["slide_id"]: x for x in region_contracts}
    messages = _contract_map(compile_messages, fixture)
    frameworks = _contract_map(compile_frameworks, fixture)
    diagrams = _contract_map(compile_diagrams, fixture)
    timelines = _contract_map(compile_timelines, fixture)
    matrices = _contract_map(compile_matrices, fixture)
    charts = _contract_map(compile_charts, fixture)
    metrics = _contract_map(compile_metrics, fixture)

    title_base = brand.get("language", {}).get("max_title_chars_zh", 28)
    title_lines = lock.get("typography", {}).get("max_title_lines", 2)
    body_min = float(lock.get("typography", {}).get("min_body_font_pt", 15))
    title_min = max(24.0, body_min + 9.0)
    stage_title_min = max(34.0, body_min + 18.0)
    validator = Draft202012Validator(load(ROOT / "schemas" / "content-budget.schema.json"))

    reports = []
    errors = []
    for sid, slide in sorted(slides.items(), key=lambda x: x[1]["order"]):
        selection = selections[sid]
        if "diagnostic" in selection:
            continue
        checks = []
        region_contract = regions[sid]
        slide_regions = region_contract["regions"]
        primary = slide_regions.get("primary")
        message = messages.get(sid)

        claim = slide.get("claim")
        if claim:
            role = slide["role"]
            expression_id = selection["expression_id"]
            semantic_lines = 1 if expression_id == "stage-statement" and role in {"open", "transition", "close"} else title_lines
            factor = 0.85 if semantic_lines == 1 else 1.0
            if role == "reference":
                factor = 1.15
            checks.append(
                semantic_check(
                    "headline.semantic",
                    claim["text"],
                    title_base * semantic_lines * factor,
                    claim["id"],
                )
            )

            claim_region_name = None
            if message:
                for region_name, binding in message.get("region_bindings", {}).items():
                    if binding.get("content") == "claim":
                        claim_region_name = region_name
                        break
            if not claim_region_name:
                claim_region_name = "headline" if "headline" in slide_regions else "primary"
            claim_box = slide_regions.get(claim_region_name)
            if claim_box:
                font = stage_title_min if expression_id == "stage-statement" else title_min
                checks.append(
                    geometry_check(
                        "headline.geometry",
                        claim["text"],
                        claim_box,
                        font,
                        max_lines=semantic_lines,
                        ref=claim["id"],
                    )
                )

        if message:
            content = message.get("content", {})
            bindings = message.get("region_bindings", {})
            purpose = content.get("purpose", {})
            purpose_region_name = next(
                (name for name, binding in bindings.items() if binding.get("content") == "purpose"),
                None,
            )
            if purpose and purpose_region_name in slide_regions:
                box = slide_regions[purpose_region_name]
                values = [(key, text) for key, text in purpose.items() if text]
                for i, (key, text) in enumerate(values):
                    checks.append(semantic_check(f"purpose.{key}.semantic", text, 72, f"{sid}.purpose.{key}"))
                    checks.append(
                        geometry_check(
                            f"purpose.{key}.geometry",
                            text,
                            _subbox_vertical(box, i, len(values), gap=0.015),
                            body_min,
                            ref=f"{sid}.purpose.{key}",
                        )
                    )

            decision = content.get("decision", {})
            decision_region_name = next(
                (name for name, binding in bindings.items() if binding.get("content") == "decision"),
                None,
            )
            if decision and decision_region_name in slide_regions:
                box = slide_regions[decision_region_name]
                asks = decision.get("asks", [])
                rows = max(1, len(asks) + 1)
                checks.append(
                    geometry_check(
                        "decision.question.geometry",
                        decision.get("question", ""),
                        _subbox_vertical(box, 0, rows, gap=0.012),
                        max(body_min + 1, 16),
                        max_lines=2,
                        ref=f"{sid}.decision.question",
                    )
                )
                for i, ask in enumerate(asks, 1):
                    checks.append(semantic_check(f"decision.ask.{i}.semantic", ask.get("label", ""), 28, ask.get("id")))
                    checks.append(
                        geometry_check(
                            f"decision.ask.{i}.geometry",
                            ask.get("label", ""),
                            _subbox_vertical(box, i, rows, gap=0.012),
                            max(body_min + 1, 16),
                            max_lines=2,
                            ref=ask.get("id"),
                        )
                    )

            actions = content.get("actions", [])
            action_region_name = next(
                (name for name, binding in bindings.items() if binding.get("content") == "actions"),
                None,
            )
            if actions and action_region_name in slide_regions:
                box = slide_regions[action_region_name]
                for i, action in enumerate(actions):
                    checks.append(semantic_check(f"action.{i+1}.semantic", action.get("text", ""), 34, action.get("id")))
                    checks.append(
                        geometry_check(
                            f"action.{i+1}.geometry",
                            action.get("text", ""),
                            _subbox_vertical(box, i, len(actions), gap=0.012),
                            max(body_min - 1, 12),
                            max_lines=2,
                            ref=action.get("id"),
                        )
                    )

        framework = frameworks.get(sid)
        if framework and primary:
            boxes = framework["local_layout"]["item_boxes"]
            for i, (item, local_box) in enumerate(zip(framework["items"], boxes), 1):
                item_box = _map_local(local_box, primary)
                label_box = {
                    "x": item_box["x"],
                    "y": item_box["y"],
                    "w": item_box["w"],
                    "h": item_box["h"] * (0.38 if item.get("description") else 1.0),
                }
                checks.append(semantic_check(f"framework.item.{i}.label.semantic", item["label"], 20, item.get("id")))
                checks.append(
                    geometry_check(
                        f"framework.item.{i}.label.geometry",
                        item["label"],
                        label_box,
                        max(body_min, 13),
                        max_lines=2,
                        ref=item.get("id"),
                    )
                )
                if item.get("description"):
                    desc_box = {
                        "x": item_box["x"],
                        "y": item_box["y"] + item_box["h"] * 0.40,
                        "w": item_box["w"],
                        "h": item_box["h"] * 0.60,
                    }
                    checks.append(semantic_check(f"framework.item.{i}.description.semantic", item["description"], 52, item.get("id")))
                    checks.append(
                        geometry_check(
                            f"framework.item.{i}.description.geometry",
                            item["description"],
                            desc_box,
                            max(body_min - 2, 11),
                            ref=item.get("id"),
                        )
                    )

        diagram = diagrams.get(sid)
        if diagram and primary:
            for node in diagram["graph"]["nodes"]:
                node_box = _map_local(node["box"], primary)
                checks.append(
                    geometry_check(
                        f"diagram.node.{node['id']}",
                        node["label"],
                        node_box,
                        max(body_min - 2, 11),
                        max_lines=3,
                        ref=node["id"],
                    )
                )

        timeline = timelines.get(sid)
        if timeline and primary:
            for item in timeline["items"]:
                item_box = _map_local(item["box"], primary)
                checks.append(
                    geometry_check(
                        f"timeline.item.{item['id']}",
                        item["label"],
                        item_box,
                        max(body_min - 2, 11),
                        max_lines=3,
                        ref=item["id"],
                    )
                )

        matrix = matrices.get(sid)
        if matrix:
            if matrix["layout"]["strategy"] == "table_grid" and primary:
                grid = matrix["layout"]["grid"]
                grid_abs = _map_local(grid["box"], primary)
                dimensions = matrix["comparison"]["dimensions"]
                items = matrix["comparison"]["items"]
                label_w = grid_abs["w"] * grid["label_column_width"]
                data_w = max(0.001, grid_abs["w"] - label_w)
                header_h = grid_abs["h"] * grid["header_height"]
                dim_w = data_w / max(1, len(dimensions))
                row_h = max(0.001, (grid_abs["h"] - header_h) / max(1, len(items)))
                for i, dim in enumerate(dimensions):
                    box = {"x": grid_abs["x"] + label_w + i * dim_w, "y": grid_abs["y"], "w": dim_w, "h": header_h}
                    checks.append(geometry_check(f"matrix.dimension.{dim['id']}", dim["label"], box, max(body_min - 2, 11), max_lines=2, ref=dim["id"]))
                for i, item in enumerate(items):
                    box = {"x": grid_abs["x"], "y": grid_abs["y"] + header_h + i * row_h, "w": label_w, "h": row_h}
                    checks.append(geometry_check(f"matrix.item.{item['id']}", item["label"], box, max(body_min - 2, 11), max_lines=2, ref=item["id"]))
            elif matrix["layout"]["strategy"] == "split_comparison":
                item_map = matrix["layout"]["split"]["item_region_map"]
                items = {item["id"]: item for item in matrix["comparison"]["items"]}
                for item_id, region_name in item_map.items():
                    if region_name in slide_regions and item_id in items:
                        box = slide_regions[region_name]
                        header_box = {"x": box["x"], "y": box["y"], "w": box["w"], "h": min(box["h"], 0.16)}
                        checks.append(geometry_check(f"comparison.item.{item_id}", items[item_id]["label"], header_box, max(body_min + 1, 14), max_lines=2, ref=item_id))
            elif matrix["layout"]["strategy"] == "risk_scatter":
                for risk in matrix["risk"]["items"]:
                    checks.append(semantic_check(f"risk.item.{risk['id']}", risk["label"], 24, risk["id"]))

        chart = charts.get(sid)
        if chart and primary and chart.get("annotations"):
            rail = chart.get("local_layout", {}).get("annotation_rail")
            if rail:
                rail_abs = _map_local(rail, primary)
                annotations = chart["annotations"]
                for i, annotation in enumerate(annotations):
                    checks.append(
                        geometry_check(
                            f"chart.annotation.{i+1}",
                            annotation["label"],
                            _subbox_vertical(rail_abs, i, len(annotations), gap=0.01),
                            max(body_min - 3, 10),
                            max_lines=4,
                            ref=annotation.get("ref"),
                        )
                    )

        metric = metrics.get(sid)
        if metric and primary:
            benchmark = metric.get("benchmark", {})
            if benchmark.get("label"):
                support_abs = _map_local(metric["layout"]["support_box"], primary)
                checks.append(
                    geometry_check(
                        "metric.benchmark_label",
                        benchmark["label"],
                        support_abs,
                        max(body_min - 1, 12),
                        max_lines=2,
                        ref=metric["proof_id"],
                    )
                )

        r = readiness.get(sid, {})
        if r.get("status") in {"source_resolution_required", "content_resolution_required"}:
            checks.append({
                "target": "unresolved_content",
                "mode": "semantic",
                "units": 0.0,
                "budget": 1.0,
                "status": "unresolved",
                "notes": r.get("reason", "content unresolved"),
            })

        statuses = {x["status"] for x in checks}
        failing_checks = [x for x in checks if x["status"] == "fail"]
        if failing_checks:
            status = "fail"
            if any(x["target"].startswith("headline") for x in failing_checks):
                action = "rewrite"
            elif len(failing_checks) >= 3:
                action = "split_slide"
            else:
                action = "reflow"
        elif "unresolved" in statuses:
            status = "unresolved"
            action = "resolve_content"
        elif "warning" in statuses:
            status = "warning"
            action = "reflow"
        else:
            status = "pass"
            action = "none"

        report = {
            "schema_version": "0.1.0",
            "slide_id": sid,
            "status": status,
            "checks": checks,
            "recommended_action": action,
        }
        for error in validator.iter_errors(report):
            errors.append(f"{fixture.name}/{sid}: {error.message}")
        reports.append(report)

    return reports, errors


def estimate_all():
    reports = []
    errors = []
    for fixture in sorted(
        p for p in (ROOT / "fixtures").iterdir()
        if p.is_dir() and (p / "deck-brief.json").exists()
    ):
        fixture_reports, fixture_errors = estimate_fixture(fixture)
        reports.extend({"fixture": fixture.name, **report} for report in fixture_reports)
        errors.extend(fixture_errors)
    return reports, errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("fixture", nargs="?")
    args = parser.parse_args()
    if args.fixture:
        fixture = Path(args.fixture)
        if not fixture.is_absolute():
            fixture = ROOT / fixture
        reports, errors = estimate_fixture(fixture)
    else:
        reports, errors = estimate_all()
    if errors:
        print("FAIL content budget")
        for error in errors:
            print(f"- {error}")
        return 1
    print(json.dumps(reports, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
