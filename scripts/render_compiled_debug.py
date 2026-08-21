#!/usr/bin/env python3
from __future__ import annotations

import argparse
import html
import json
from pathlib import Path

from build_resolution_plan import build_fixture as build_resolution_plan
from compile_deck import compile_fixture
from project_design import require_project_brand
from select_expressions import ROOT, load


WIDTH = 1280
HEIGHT = 720


def _esc(value):
    return html.escape(str(value), quote=True)


def _px(box):
    return {
        "x": box["x"] * WIDTH,
        "y": box["y"] * HEIGHT,
        "w": box["w"] * WIDTH,
        "h": box["h"] * HEIGHT,
    }


def _map_local(local, region):
    return {
        "x": region["x"] + local["x"] * region["w"],
        "y": region["y"] + local["y"] * region["h"],
        "w": local["w"] * region["w"],
        "h": local["h"] * region["h"],
    }


def _rect(box, *, stroke="#7A8794", fill="none", dash="", opacity=1.0, label=None, label_color="#7A8794"):
    p = _px(box)
    dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
    parts = [
        f'<rect x="{p["x"]:.1f}" y="{p["y"]:.1f}" width="{p["w"]:.1f}" height="{p["h"]:.1f}" '
        f'fill="{fill}" fill-opacity="{opacity:.2f}" stroke="{stroke}" stroke-width="1.5"{dash_attr}/>'
    ]
    if label:
        parts.append(
            f'<text x="{p["x"] + 6:.1f}" y="{p["y"] + 16:.1f}" font-size="11" fill="{label_color}">{_esc(label)}</text>'
        )
    return "\n".join(parts)


def _text(x, y, text, *, size=18, fill="#111111", weight=400, anchor="start", opacity=1.0):
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" font-weight="{weight}" '
        f'fill="{fill}" text-anchor="{anchor}" fill-opacity="{opacity:.2f}">{_esc(text)}</text>'
    )


def _claim_svg(slide, regions, text_color):
    claim = slide.get("claim") or {}
    text = claim.get("text")
    if not text:
        return []
    target = regions.get("headline") or regions.get("primary")
    if not target:
        return []
    p = _px(target)
    # Debug preview intentionally shows full claim in <title>; visible text is clipped for geometry QA only.
    visible = text if len(text) <= 52 else text[:49] + "…"
    return [
        f"<title>{_esc(text)}</title>",
        _text(p["x"] + 4, p["y"] + min(34, p["h"] * 0.55), visible, size=24, fill=text_color, weight=600),
    ]


def _render_chart(contract, primary):
    parts = []
    layout = contract.get("local_layout", {})
    for name, box in layout.items():
        if isinstance(box, dict) and {"x", "y", "w", "h"}.issubset(box):
            parts.append(_rect(_map_local(box, primary), stroke="#3C7DC4", fill="#3C7DC4", opacity=0.05, label=f"chart:{name}", label_color="#3C7DC4"))
    return parts


def _render_diagram(contract, primary, text_color):
    parts = []
    nodes = contract.get("graph", {}).get("nodes", [])
    node_by_id = {node["id"]: node for node in nodes}
    for edge in contract.get("graph", {}).get("edges", []):
        a = node_by_id.get(edge.get("from"))
        b = node_by_id.get(edge.get("to"))
        if not a or not b:
            continue
        ab = _map_local(a["box"], primary)
        bb = _map_local(b["box"], primary)
        ap, bp = _px(ab), _px(bb)
        x1, y1 = ap["x"] + ap["w"] / 2, ap["y"] + ap["h"] / 2
        x2, y2 = bp["x"] + bp["w"] / 2, bp["y"] + bp["h"] / 2
        parts.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="#8B95A1" stroke-width="1.5"/>')
    for node in nodes:
        box = _map_local(node["box"], primary)
        parts.append(_rect(box, stroke="#6878D8", fill="#6878D8", opacity=0.08, label=f"node:{node['id']}", label_color="#6878D8"))
        p = _px(box)
        label = node.get("label", node["id"])
        visible = label if len(label) <= 28 else label[:25] + "…"
        parts.append(_text(p["x"] + p["w"] / 2, p["y"] + p["h"] / 2 + 5, visible, size=12, fill=text_color, anchor="middle"))
    return parts


def _render_timeline(contract, primary, text_color):
    parts = []
    items = contract.get("items", [])
    if items:
        p = _px(primary)
        y = p["y"] + p["h"] * 0.58
        parts.append(f'<line x1="{p["x"] + 20:.1f}" y1="{y:.1f}" x2="{p["x"] + p["w"] - 20:.1f}" y2="{y:.1f}" stroke="#5A8F67" stroke-width="2"/>')
    for item in items:
        box = _map_local(item["box"], primary)
        parts.append(_rect(box, stroke="#5A8F67", fill="#5A8F67", opacity=0.06, label=f"timeline:{item['id']}", label_color="#5A8F67"))
        p = _px(box)
        label = item.get("label", item["id"])
        visible = label if len(label) <= 24 else label[:21] + "…"
        parts.append(_text(p["x"] + p["w"] / 2, p["y"] + p["h"] / 2 + 4, visible, size=11, fill=text_color, anchor="middle"))
    return parts


def _render_matrix(contract, regions, text_color):
    parts = []
    strategy = contract.get("layout", {}).get("strategy")
    if strategy == "table_grid" and "primary" in regions:
        local = contract["layout"]["grid"]["box"]
        parts.append(_rect(_map_local(local, regions["primary"]), stroke="#B47835", fill="#B47835", opacity=0.05, label="matrix:grid", label_color="#B47835"))
    elif strategy == "risk_scatter" and "primary" in regions:
        local = contract["layout"]["risk_plot"]["box"]
        plot = _map_local(local, regions["primary"])
        parts.append(_rect(plot, stroke="#B45F5F", fill="#B45F5F", opacity=0.04, label="risk:plot", label_color="#B45F5F"))
        pp = _px(plot)
        for item in contract.get("risk", {}).get("items", []):
            pos = item.get("position", {})
            x = pp["x"] + pos.get("x", 0.5) * pp["w"]
            y = pp["y"] + pos.get("y", 0.5) * pp["h"]
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="6" fill="#B45F5F"/>')
            parts.append(_text(x + 9, y + 4, item.get("label", item["id"]), size=10, fill=text_color))
    elif strategy == "split_comparison":
        for item_id, region_name in contract.get("layout", {}).get("split", {}).get("item_region_map", {}).items():
            if region_name in regions:
                parts.append(_rect(regions[region_name], stroke="#B47835", fill="#B47835", opacity=0.04, label=f"compare:{item_id}", label_color="#B47835"))
    return parts


def _render_metric(contract, primary, text_color):
    parts = []
    for name, box in contract.get("layout", {}).items():
        if isinstance(box, dict) and {"x", "y", "w", "h"}.issubset(box):
            abs_box = _map_local(box, primary)
            parts.append(_rect(abs_box, stroke="#8E5CAA", fill="#8E5CAA", opacity=0.05, label=f"metric:{name}", label_color="#8E5CAA"))
    if contract.get("value"):
        p = _px(_map_local(contract["layout"]["value_box"], primary))
        value = contract["value"]["value"]
        unit = contract["value"].get("unit", "")
        parts.append(_text(p["x"] + p["w"] / 2, p["y"] + p["h"] / 2 + 12, f"{value:g} {unit}".strip(), size=36, fill=text_color, weight=700, anchor="middle"))
    else:
        p = _px(primary)
        parts.append(_text(p["x"] + p["w"] / 2, p["y"] + p["h"] / 2, "DATA REQUIRED", size=18, fill="#B45F5F", weight=700, anchor="middle"))
    return parts


def _render_framework(contract, primary, text_color):
    parts = []
    boxes = contract.get("local_layout", {}).get("item_boxes", [])
    for item, local in zip(contract.get("items", []), boxes):
        box = _map_local(local, primary)
        parts.append(_rect(box, stroke="#4D8A8A", fill="#4D8A8A", opacity=0.05, label=f"framework:{item['id']}", label_color="#4D8A8A"))
        p = _px(box)
        parts.append(_text(p["x"] + p["w"] / 2, p["y"] + 28, item.get("label", item["id"]), size=12, fill=text_color, weight=600, anchor="middle"))
    return parts


def _render_document(contract, primary, text_color):
    parts = [_rect(primary, stroke="#6C7177", fill="#6C7177", opacity=0.03, label="document:content", label_color="#6C7177")]
    p = _px(primary)
    entries = contract.get("entries", [])
    for i, entry in enumerate(entries[:6]):
        parts.append(_text(p["x"] + 14, p["y"] + 42 + i * 26, f"{entry.get('mode')}: {entry.get('source_ref')}", size=12, fill=text_color))
    return parts


def _render_asset(contract, regions, text_color):
    parts = []
    primary = regions.get("primary")
    if primary:
        source_ref = contract.get("asset_binding", {}).get("source_ref", "asset")
        parts.append(_rect(primary, stroke="#4F8DB6", fill="#4F8DB6", opacity=0.04, label=f"asset:{source_ref}", label_color="#4F8DB6"))
        p = _px(primary)
        parts.append(_text(p["x"] + p["w"] / 2, p["y"] + p["h"] / 2, contract.get("asset_kind", "asset"), size=18, fill=text_color, weight=600, anchor="middle"))
    return parts


def _render_message(contract, regions, text_color):
    parts = []
    for region_name, binding in contract.get("region_bindings", {}).items():
        if region_name not in regions:
            continue
        box = regions[region_name]
        parts.append(_rect(box, stroke="#8F7AAE", fill="#8F7AAE", opacity=0.025, label=f"message:{binding.get('content')}", label_color="#8F7AAE"))
    return parts


def render_slide(slide: dict, brand: dict, qa_mode: bool):
    tokens = brand.get("tokens", {}).get("colors", {})
    background = tokens.get("surface", tokens.get("background", "#FFFFFF"))
    text_color = tokens.get("text_primary", "#17191C")
    regions = slide["region_layout"]["regions"]
    internal = slide["internal_contract"]
    compiler = internal["compiler"]
    contract = internal["contract"]

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" viewBox="0 0 {WIDTH} {HEIGHT}">',
        f'<rect width="{WIDTH}" height="{HEIGHT}" fill="{background}"/>',
    ]
    for name, region in regions.items():
        parts.append(_rect(region, stroke="#B8C0C9", dash="5 5", label=f"region:{name}", label_color="#8A949E"))

    parts.extend(_claim_svg(slide, regions, text_color))
    primary = regions.get("primary")
    if compiler == "chart" and primary:
        parts.extend(_render_chart(contract, primary))
    elif compiler == "diagram" and primary:
        parts.extend(_render_diagram(contract, primary, text_color))
    elif compiler == "timeline" and primary:
        parts.extend(_render_timeline(contract, primary, text_color))
    elif compiler == "matrix":
        parts.extend(_render_matrix(contract, regions, text_color))
    elif compiler == "asset":
        parts.extend(_render_asset(contract, regions, text_color))
    elif compiler == "metric" and primary:
        parts.extend(_render_metric(contract, primary, text_color))
    elif compiler == "message":
        parts.extend(_render_message(contract, regions, text_color))
    elif compiler == "framework" and primary:
        parts.extend(_render_framework(contract, primary, text_color))
    elif compiler == "document" and primary:
        parts.extend(_render_document(contract, primary, text_color))

    status_text = f"{slide['slide_id']} · {compiler} · {slide['readiness']} · {slide['promotion_status']}"
    parts.append(_text(18, HEIGHT - 18, status_text, size=11, fill="#808890"))
    if qa_mode and slide["promotion_status"] not in {"not_required", "verified"}:
        parts.append(
            f'<g transform="translate({WIDTH/2:.1f},{HEIGHT/2:.1f}) rotate(-18)">'
            f'<text text-anchor="middle" font-size="64" font-weight="700" fill="#C44" fill-opacity="0.14">UNRESOLVED · QA PREVIEW</text></g>'
        )
    parts.append("</svg>")
    return "\n".join(parts)


def _load_results(path: Path | None):
    if path is None:
        return []
    payload = load(path)
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict) and isinstance(payload.get("results"), list):
        return payload["results"]
    raise ValueError("Results must be a JSON array or an object with results[].")


def render_fixture(fixture: Path, output_dir: Path, *, results=None, allow_unresolved=False):
    compiled = compile_fixture(fixture, results or [])
    if compiled["build_status"] == "failed":
        raise RuntimeError(f"Compiled deck failed: {compiled['diagnostics']}")
    if compiled["build_status"] != "render_ready" and not allow_unresolved:
        raise RuntimeError(
            f"Production debug render requires build_status=render_ready; got={compiled['build_status']}. Use allow_unresolved only for QA geometry preview."
        )

    brand = require_project_brand(fixture)
    output_dir.mkdir(parents=True, exist_ok=True)
    files = []
    for slide in compiled["slides"]:
        filename = f"{slide['order']:02d}-{slide['slide_id']}.svg"
        path = output_dir / filename
        path.write_text(
            render_slide(slide, brand, qa_mode=compiled["build_status"] != "render_ready"),
            encoding="utf-8",
        )
        files.append(path)

    index = output_dir / "index.html"
    cards = "\n".join(
        f'<figure><img src="{_esc(path.name)}" style="width:100%;border:1px solid #ddd"><figcaption>{_esc(path.name)}</figcaption></figure>'
        for path in files
    )
    index.write_text(
        "<!doctype html><meta charset=utf-8><title>PPT Skills Debug Preview</title>"
        "<style>body{font-family:system-ui;margin:24px;background:#eee}main{display:grid;grid-template-columns:repeat(auto-fit,minmax(520px,1fr));gap:18px}figure{margin:0;background:white;padding:10px}figcaption{font-size:12px;color:#666;margin-top:6px}</style>"
        f"<h1>Debug Preview · {_esc(compiled['deck_id'])} · {_esc(compiled['build_status'])}</h1><main>{cards}</main>",
        encoding="utf-8",
    )
    return compiled, files, index


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("fixture", nargs="?", default="fixtures/ceo-strategy")
    parser.add_argument("--results")
    parser.add_argument("--output", required=True)
    parser.add_argument("--allow-unresolved", action="store_true")
    args = parser.parse_args()

    fixture = Path(args.fixture)
    if not fixture.is_absolute():
        fixture = ROOT / fixture
    results_path = Path(args.results) if args.results else None
    if results_path and not results_path.is_absolute():
        results_path = ROOT / results_path
    output = Path(args.output).expanduser().resolve()

    try:
        compiled, files, index = render_fixture(
            fixture,
            output,
            results=_load_results(results_path),
            allow_unresolved=args.allow_unresolved,
        )
    except RuntimeError as exc:
        print(f"BLOCKED {exc}")
        return 2

    print(f"PASS debug render: deck={compiled['deck_id']} status={compiled['build_status']} slides={len(files)} index={index}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
