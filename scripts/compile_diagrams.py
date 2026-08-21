#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict, deque
from pathlib import Path

from jsonschema import Draft202012Validator

from compile_region_layouts import gather_sources
from diagnostics import make_diagnostic
from project_design import require_project_brand
from select_expressions import ROOT, load, select_fixture


SUPPORTED_EXPRESSIONS = {"causal-diagram", "architecture-diagram", "sequence-flow"}


def _box(x, y, w, h):
    return {
        "x": round(max(0.0, min(1.0 - w, x)), 6),
        "y": round(max(0.0, min(1.0 - h, y)), 6),
        "w": round(w, 6),
        "h": round(h, 6),
    }


def _centers(count: int, start: float = 0.10, end: float = 0.90):
    if count <= 1:
        return [(start + end) / 2]
    step = (end - start) / (count - 1)
    return [start + i * step for i in range(count)]


def _layout_layered(entities, relationships):
    ids = [e["id"] for e in entities]
    order = {node_id: i for i, node_id in enumerate(ids)}
    indegree = {node_id: 0 for node_id in ids}
    successors = {node_id: [] for node_id in ids}

    for rel in relationships:
        src, dst = rel["from"], rel["to"]
        if src not in indegree or dst not in indegree or src == dst:
            continue
        successors[src].append(dst)
        indegree[dst] += 1

    queue = deque(sorted((n for n in ids if indegree[n] == 0), key=order.get))
    layer = {node_id: 0 for node_id in ids}
    visited = []
    while queue:
        node = queue.popleft()
        visited.append(node)
        for nxt in sorted(successors[node], key=order.get):
            layer[nxt] = max(layer[nxt], layer[node] + 1)
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                queue.append(nxt)

    if len(visited) != len(ids):
        max_layer = max(layer.values(), default=0)
        for node in ids:
            if node not in visited:
                max_layer += 1
                layer[node] = max_layer

    by_layer = defaultdict(list)
    for node_id in ids:
        by_layer[layer[node_id]].append(node_id)

    layer_ids = sorted(by_layer)
    x_centers = _centers(len(layer_ids), 0.10, 0.90)
    positions = {}
    for col_i, layer_id in enumerate(layer_ids):
        members = by_layer[layer_id]
        y_centers = _centers(len(members), 0.16, 0.84)
        node_w = min(0.20, max(0.12, 0.70 / max(1, len(layer_ids))))
        node_h = min(0.14, max(0.085, 0.48 / max(1, len(members))))
        for row_i, node_id in enumerate(members):
            positions[node_id] = _box(
                x_centers[col_i] - node_w / 2,
                y_centers[row_i] - node_h / 2,
                node_w,
                node_h,
            )
    return positions, [], "left_to_right", "orthogonal"


def _layout_grouped_lanes(entities):
    group_order = []
    grouped = defaultdict(list)
    for entity in entities:
        group = entity.get("group") or "__external__"
        if group not in grouped:
            group_order.append(group)
        grouped[group].append(entity["id"])

    lane_h = 0.90 / max(1, len(group_order))
    positions = {}
    groups = []
    for lane_i, group_id in enumerate(group_order):
        lane_y = 0.05 + lane_i * lane_h
        members = grouped[group_id]
        x_centers = _centers(len(members), 0.10, 0.90)
        node_w = min(0.18, max(0.10, 0.66 / max(1, len(members))))
        node_h = min(0.11, lane_h * 0.45)
        node_y = lane_y + lane_h / 2 - node_h / 2
        for i, node_id in enumerate(members):
            positions[node_id] = _box(x_centers[i] - node_w / 2, node_y, node_w, node_h)
        if group_id != "__external__":
            groups.append({
                "id": group_id,
                "label": group_id.replace("_", " ").title(),
                "members": members,
                "box": _box(0.015, lane_y + 0.01, 0.97, max(0.04, lane_h - 0.02)),
            })
    return positions, groups, "left_to_right", "orthogonal"


def _layout_hub_spoke(entities, relationships):
    degree = defaultdict(int)
    for rel in relationships:
        degree[rel["from"]] += 1
        degree[rel["to"]] += 1
    preferred = [e for e in entities if e.get("kind") in {"software_system", "system", "core"}]
    hub = preferred[0]["id"] if preferred else max((e["id"] for e in entities), key=lambda x: (degree[x], -next(i for i, e in enumerate(entities) if e["id"] == x)))

    positions = {hub: _box(0.37, 0.36, 0.26, 0.28)}
    others = [e["id"] for e in entities if e["id"] != hub]
    count = len(others)
    for i, node_id in enumerate(others):
        angle = math.pi + (2 * math.pi * i / max(1, count))
        cx = 0.5 + 0.35 * math.cos(angle)
        cy = 0.5 + 0.33 * math.sin(angle)
        positions[node_id] = _box(cx - 0.095, cy - 0.065, 0.19, 0.13)
    return positions, [], "radial", "straight", hub


def _layout_ordered_sequence(entities):
    ids = [e["id"] for e in entities]
    positions = {}
    if len(ids) <= 6:
        x_centers = _centers(len(ids), 0.09, 0.91)
        node_w = min(0.16, max(0.10, 0.70 / max(1, len(ids))))
        for i, node_id in enumerate(ids):
            positions[node_id] = _box(x_centers[i] - node_w / 2, 0.40, node_w, 0.18)
    else:
        first = ids[: math.ceil(len(ids) / 2)]
        second = ids[len(first):]
        for row, members in enumerate((first, second)):
            x_centers = _centers(len(members), 0.09, 0.91)
            node_w = min(0.15, max(0.09, 0.68 / max(1, len(members))))
            y = 0.24 if row == 0 else 0.62
            for i, node_id in enumerate(members):
                positions[node_id] = _box(x_centers[i] - node_w / 2, y, node_w, 0.16)
    return positions, [], "left_to_right", "straight"


def _diagram_kind_and_strategy(expression_id, proof):
    kind = proof["kind"]
    if expression_id == "architecture-diagram":
        if kind == "system":
            return "system_context", "hub_spoke"
        return "container_architecture", "grouped_lanes" if any(e.get("group") for e in proof.get("entities", [])) else "layered_dag"
    if expression_id == "causal-diagram":
        preferred = set(proof.get("preferred_expressions", []))
        if kind == "mechanism":
            return "mechanism_chain", "layered_dag"
        if "driver_tree" in preferred:
            return "driver_tree", "layered_dag"
        return "cause_effect", "layered_dag"
    if expression_id == "sequence-flow":
        if kind == "sequence":
            return "sequence", "ordered_sequence"
        return "process_flow", "layered_dag"
    raise KeyError(expression_id)


def _emphasis(entity, hub_id=None):
    if entity["id"] == hub_id or entity.get("kind") in {"software_system", "outcome"}:
        return "primary"
    if entity.get("kind") in {"person", "client", "external_system", "input"}:
        return "secondary"
    return "normal"


def _semantics(proof):
    level = proof.get("uncertainty", {}).get("level", "none")
    causal = proof["kind"] in {"cause_effect", "mechanism"}
    if not causal:
        status = "not_applicable"
    elif proof.get("mode") == "synthesis" or level in {"medium", "high"}:
        status = "hypothesized"
    else:
        status = "asserted"
    return {
        "uncertainty_level": level,
        "causal_status": status,
        "caution_required": status == "hypothesized",
    }


def compile_fixture(fixture: Path):
    selections = {x["slide_id"]: x for x in select_fixture(fixture)}
    slides = {x["id"]: x for x in load(fixture / "slides.json")}
    proofs_by_id = {x["id"]: x for x in load(fixture / "proofs.json")}
    brand = require_project_brand(fixture)
    deck = load(fixture / "deck-brief.json")
    validator = Draft202012Validator(load(ROOT / "schemas" / "diagram-contract.schema.json"))
    diagram_style = brand.get("data_visualization", {}).get("diagrams", {})

    contracts = []
    diagnostics = []
    for sid, selection in selections.items():
        if "diagnostic" in selection:
            continue
        if selection["expression_family"] not in {"diagram", "flow", "hierarchy", "network"}:
            continue
        expression_id = selection["expression_id"]
        if expression_id not in SUPPORTED_EXPRESSIONS:
            diagnostics.append(make_diagnostic(
                code="PROOF_EXPRESSION_MISMATCH",
                severity="error",
                owner="visual",
                message="Selected diagram expression has no internal diagram compiler mapping.",
                artifact={"deck_id": deck["deck_id"], "slide_id": sid},
                details={"expression_id": expression_id},
                repair={"strategy": "reselect_expression", "target_owner": "visual", "notes": "Add a diagram compiler mapping or choose a supported graph expression."},
            ))
            continue

        slide = slides[sid]
        proof_candidates = [
            proofs_by_id[r]
            for r in slide.get("proof_refs", [])
            if r in proofs_by_id and proofs_by_id[r].get("entities") and proofs_by_id[r].get("relationships")
        ]
        if not proof_candidates:
            diagnostics.append(make_diagnostic(
                code="GRAPH_INTEGRITY",
                severity="error",
                owner="proof",
                message="Diagram expression requires a proof with explicit entities and relationships.",
                artifact={"deck_id": deck["deck_id"], "slide_id": sid},
                details={"proof_refs": slide.get("proof_refs", []), "expression_id": expression_id},
                repair={"strategy": "repair_proof", "target_owner": "proof", "notes": "Declare graph entities and relationships; do not let the renderer invent missing nodes or edges."},
            ))
            continue
        proof = proof_candidates[0]
        entity_ids = {e["id"] for e in proof["entities"]}
        broken = [r for r in proof["relationships"] if r["from"] not in entity_ids or r["to"] not in entity_ids]
        if broken:
            diagnostics.append(make_diagnostic(
                code="GRAPH_INTEGRITY",
                severity="error",
                owner="proof",
                message="Diagram proof contains relationships that reference undeclared entities.",
                artifact={"deck_id": deck["deck_id"], "slide_id": sid, "proof_id": proof["id"]},
                details={"broken_relationships": broken},
                repair={"strategy": "repair_proof", "target_owner": "proof", "notes": "Declare every relationship endpoint explicitly in Proof.entities."},
            ))
            continue

        diagram_kind, strategy = _diagram_kind_and_strategy(expression_id, proof)
        hub_id = None
        if strategy == "hub_spoke":
            positions, groups, flow_direction, routing, hub_id = _layout_hub_spoke(proof["entities"], proof["relationships"])
        elif strategy == "grouped_lanes":
            positions, groups, flow_direction, routing = _layout_grouped_lanes(proof["entities"])
        elif strategy == "ordered_sequence":
            positions, groups, flow_direction, routing = _layout_ordered_sequence(proof["entities"])
        else:
            positions, groups, flow_direction, routing = _layout_layered(proof["entities"], proof["relationships"])

        nodes = []
        for entity in proof["entities"]:
            node = {
                "id": entity["id"],
                "label": entity["label"],
                "kind": entity.get("kind", "node"),
                "emphasis": _emphasis(entity, hub_id),
                "box": positions[entity["id"]],
            }
            if entity.get("group"):
                node["group"] = entity["group"]
            nodes.append(node)

        edges = []
        for rel in proof["relationships"]:
            edge = {
                "from": rel["from"],
                "to": rel["to"],
                "kind": rel["kind"],
                "direction": rel.get("direction", "forward"),
                "routing": routing,
                "emphasis": "normal",
            }
            if rel.get("label"):
                edge["label"] = rel["label"]
            if rel.get("protocol"):
                edge["protocol"] = rel["protocol"]
            edges.append(edge)

        stage = slide.get("context", {}).get("stage", {})
        progressive = stage.get("reveal", "none") != "none" or stage.get("motion_intent", "none") != "none"
        contract = {
            "schema_version": "0.1.0",
            "slide_id": sid,
            "target_region": "primary",
            "expression_id": expression_id,
            "proof_id": proof["id"],
            "diagram_kind": diagram_kind,
            "data_binding": {
                "mode": "proof_graph",
                "proof_ref": proof["id"],
                "source_refs": sorted(gather_sources(proof["id"], proofs_by_id)),
                "status": "resolved",
            },
            "abstraction": proof.get("abstraction", {}),
            "graph": {"nodes": nodes, "edges": edges, "groups": groups},
            "layout": {
                "strategy": strategy,
                "flow_direction": flow_direction,
                "routing": routing,
                "progressive_reveal": progressive,
            },
            "semantics": _semantics(proof),
            "style": {
                "node_treatment": "semantic_node",
                "external_node_treatment": "quiet_outline",
                "line_weight": diagram_style.get("line_weight", "light"),
                "arrow_style": diagram_style.get("arrow_style", "simple"),
                "semantic_color_usage": diagram_style.get("semantic_color_usage", "low"),
            },
            "fidelity": {
                "preserve_nodes": True,
                "preserve_edges": True,
                "preserve_labels": True,
                "allow_synthetic_nodes": False,
                "allow_synthetic_edges": False,
            },
        }

        for err in validator.iter_errors(contract):
            where = ".".join(str(x) for x in err.absolute_path) or "<root>"
            diagnostics.append(make_diagnostic(
                code="GRAPH_INTEGRITY",
                severity="error",
                owner="visual",
                message="Compiled diagram contract failed schema validation.",
                artifact={"deck_id": deck["deck_id"], "slide_id": sid, "proof_id": proof["id"]},
                details={"schema_path": where, "schema_error": err.message},
                repair={"strategy": "repair_proof", "target_owner": "proof", "notes": "Repair graph semantics or diagram compiler mapping."},
            ))
        contracts.append(contract)

    return contracts, diagnostics


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("fixture", nargs="?", default="fixtures/software-architecture")
    args = ap.parse_args()
    fixture = Path(args.fixture)
    if not fixture.is_absolute():
        fixture = ROOT / fixture
    contracts, diagnostics = compile_fixture(fixture)
    if diagnostics:
        print("FAIL diagram compile")
        for diagnostic in diagnostics:
            print(json.dumps(diagnostic, ensure_ascii=False))
        return 1
    print(json.dumps(contracts, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
