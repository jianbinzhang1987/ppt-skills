#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path

from compile_diagrams import compile_fixture as compile_diagrams
from compile_region_layouts import compile_fixture as compile_regions
from select_expressions import ROOT, load, select_fixture


def _overlap(a, b):
    return (
        a["x"] < b["x"] + b["w"]
        and a["x"] + a["w"] > b["x"]
        and a["y"] < b["y"] + b["h"]
        and a["y"] + a["h"] > b["y"]
    )


def _edge_tuple(edge):
    return (
        edge["from"],
        edge["to"],
        edge["kind"],
        edge.get("direction", "forward"),
        edge.get("label", ""),
        edge.get("protocol", ""),
    )


def validate_all():
    errors = []
    fixture_dirs = sorted(
        p for p in (ROOT / "fixtures").iterdir()
        if p.is_dir() and (p / "deck-brief.json").exists()
    )
    total = 0
    kinds = set()
    strategies = set()

    for fixture in fixture_dirs:
        selections = {x["slide_id"]: x for x in select_fixture(fixture)}
        expected = {
            sid for sid, selection in selections.items()
            if "diagnostic" not in selection and selection["expression_family"] in {"diagram", "flow", "hierarchy", "network"}
        }
        contracts, diagnostics = compile_diagrams(fixture)
        if diagnostics:
            for diagnostic in diagnostics:
                errors.append(f"{fixture.name}: {diagnostic['code']}: {diagnostic['message']}")
            continue
        by_slide = {c["slide_id"]: c for c in contracts}
        if set(by_slide) != expected:
            errors.append(f"{fixture.name}: diagram contract slide set mismatch expected={sorted(expected)} actual={sorted(by_slide)}")

        region_contracts, region_diagnostics = compile_regions(fixture)
        if region_diagnostics:
            errors.append(f"{fixture.name}: region compiler diagnostics prevent diagram validation")
            continue
        regions_by_slide = {c["slide_id"]: c for c in region_contracts}
        proofs = {p["id"]: p for p in load(fixture / "proofs.json")}

        for sid, contract in by_slide.items():
            total += 1
            kinds.add(contract["diagram_kind"])
            strategies.add(contract["layout"]["strategy"])
            proof = proofs[contract["proof_id"]]

            if contract["target_region"] != "primary":
                errors.append(f"{fixture.name}/{sid}: diagram must target primary region")
            if sid not in regions_by_slide or "primary" not in regions_by_slide[sid]["regions"]:
                errors.append(f"{fixture.name}/{sid}: compiled slide region layout has no primary region")

            source_nodes = {e["id"]: e for e in proof.get("entities", [])}
            compiled_nodes = {n["id"]: n for n in contract["graph"]["nodes"]}
            if set(source_nodes) != set(compiled_nodes):
                errors.append(f"{fixture.name}/{sid}: node IDs changed during compilation")
            for node_id, source in source_nodes.items():
                compiled = compiled_nodes.get(node_id)
                if compiled and source["label"] != compiled["label"]:
                    errors.append(f"{fixture.name}/{sid}: label changed for node={node_id}")

            source_edges = {_edge_tuple(e) for e in proof.get("relationships", [])}
            compiled_edges = {_edge_tuple(e) for e in contract["graph"]["edges"]}
            if source_edges != compiled_edges:
                errors.append(f"{fixture.name}/{sid}: edge semantics changed during compilation")

            nodes = contract["graph"]["nodes"]
            for node in nodes:
                box = node["box"]
                if box["x"] + box["w"] > 1 + 1e-9 or box["y"] + box["h"] > 1 + 1e-9:
                    errors.append(f"{fixture.name}/{sid}: node={node['id']} exceeds local primary-region bounds")
            for i in range(len(nodes)):
                for j in range(i + 1, len(nodes)):
                    if _overlap(nodes[i]["box"], nodes[j]["box"]):
                        errors.append(f"{fixture.name}/{sid}: node overlap {nodes[i]['id']} <-> {nodes[j]['id']}")

            node_ids = set(compiled_nodes)
            for edge in contract["graph"]["edges"]:
                if edge["from"] not in node_ids or edge["to"] not in node_ids:
                    errors.append(f"{fixture.name}/{sid}: compiled edge references unknown node")

            for group in contract["graph"]["groups"]:
                if not set(group["members"]).issubset(node_ids):
                    errors.append(f"{fixture.name}/{sid}: group={group['id']} references unknown members")
                box = group["box"]
                if box["x"] + box["w"] > 1 + 1e-9 or box["y"] + box["h"] > 1 + 1e-9:
                    errors.append(f"{fixture.name}/{sid}: group={group['id']} exceeds local bounds")

            if contract["fidelity"]["allow_synthetic_nodes"] or contract["fidelity"]["allow_synthetic_edges"]:
                errors.append(f"{fixture.name}/{sid}: synthetic graph content must remain forbidden")

            if proof["kind"] in {"system", "architecture"}:
                abstraction = contract["abstraction"]
                if not abstraction.get("model") or not abstraction.get("level"):
                    errors.append(f"{fixture.name}/{sid}: architecture diagram requires explicit abstraction model and level")

            if proof["kind"] in {"cause_effect", "mechanism"} and proof.get("uncertainty", {}).get("level") in {"medium", "high"}:
                if contract["semantics"]["causal_status"] != "hypothesized" or not contract["semantics"].get("caution_required"):
                    errors.append(f"{fixture.name}/{sid}: uncertain causal diagram must be marked hypothesized with caution")

            expected_strategy = {
                "system_context": "hub_spoke",
                "mechanism_chain": "layered_dag",
                "cause_effect": "layered_dag",
                "driver_tree": "layered_dag",
                "process_flow": "layered_dag",
                "sequence": "ordered_sequence",
            }.get(contract["diagram_kind"])
            if contract["diagram_kind"] == "container_architecture":
                expected_strategy = "grouped_lanes" if any(e.get("group") for e in proof.get("entities", [])) else "layered_dag"
            if expected_strategy and contract["layout"]["strategy"] != expected_strategy:
                errors.append(f"{fixture.name}/{sid}: expected strategy={expected_strategy}, got={contract['layout']['strategy']}")

    stats = {
        "fixtures": len(fixture_dirs),
        "diagrams": total,
        "kinds": sorted(kinds),
        "strategies": sorted(strategies),
    }
    return errors, stats


def main() -> int:
    errors, stats = validate_all()
    if errors:
        print("FAIL diagram compiler")
        for error in errors:
            print(f"- {error}")
        return 1
    print("PASS diagram compiler")
    print(f"- fixtures={stats['fixtures']} diagrams={stats['diagrams']}")
    print(f"- kinds={','.join(stats['kinds'])}")
    print(f"- strategies={','.join(stats['strategies'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
