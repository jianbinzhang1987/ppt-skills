#!/usr/bin/env python3
from __future__ import annotations

from compile_region_layouts import compile_fixture as compile_regions, gather_sources
from compile_timelines import compile_fixture as compile_timelines
from select_expressions import ROOT, load, select_fixture


def _overlap(a, b):
    return (
        a["x"] < b["x"] + b["w"]
        and a["x"] + a["w"] > b["x"]
        and a["y"] < b["y"] + b["h"]
        and a["y"] + a["h"] > b["y"]
    )


def validate_all():
    errors = []
    fixture_dirs = sorted(
        p for p in (ROOT / "fixtures").iterdir()
        if p.is_dir() and (p / "deck-brief.json").exists()
    )
    total = 0
    kinds = set()

    for fixture in fixture_dirs:
        selections = {x["slide_id"]: x for x in select_fixture(fixture)}
        expected = {
            sid for sid, selection in selections.items()
            if "diagnostic" not in selection and selection["expression_family"] == "timeline"
        }
        contracts, diagnostics = compile_timelines(fixture)
        if diagnostics:
            for diagnostic in diagnostics:
                errors.append(f"{fixture.name}: {diagnostic['code']}: {diagnostic['message']}")
            continue
        by_slide = {c["slide_id"]: c for c in contracts}
        if set(by_slide) != expected:
            errors.append(f"{fixture.name}: timeline contract slide set mismatch expected={sorted(expected)} actual={sorted(by_slide)}")

        region_contracts, region_diagnostics = compile_regions(fixture)
        if region_diagnostics:
            errors.append(f"{fixture.name}: region compiler diagnostics prevent timeline validation")
            continue
        regions_by_slide = {c["slide_id"]: c for c in region_contracts}
        slides = {s["id"]: s for s in load(fixture / "slides.json")}
        proofs = {p["id"]: p for p in load(fixture / "proofs.json")}
        actions_path = fixture / "actions.json"
        actions = {a["id"]: a for a in load(actions_path)} if actions_path.exists() else {}

        for sid, contract in by_slide.items():
            total += 1
            kinds.add(contract["timeline_kind"])
            if sid not in regions_by_slide or "primary" not in regions_by_slide[sid]["regions"]:
                errors.append(f"{fixture.name}/{sid}: compiled slide region layout has no primary region")
            if contract["target_region"] != "primary":
                errors.append(f"{fixture.name}/{sid}: timeline must target primary region")
            if contract["data_binding"]["status"] != "resolved":
                errors.append(f"{fixture.name}/{sid}: structured timeline data should be resolved before rendering")

            slide = slides[sid]
            compiled_items = contract["items"]
            compiled_ids = [item["id"] for item in compiled_items]
            mode = contract["data_binding"]["mode"]
            if mode == "action_refs":
                expected_ids = slide.get("action_refs", [])
                if compiled_ids != expected_ids:
                    errors.append(f"{fixture.name}/{sid}: action timeline changed author-provided action order")
                for item, action_id in zip(compiled_items, expected_ids):
                    action = actions[action_id]
                    if item["label"] != action["text"]:
                        errors.append(f"{fixture.name}/{sid}: action label changed for {action_id}")
                    if item.get("owners") != action["owners"] or item.get("status") != action["status"]:
                        errors.append(f"{fixture.name}/{sid}: action owner/status changed for {action_id}")
                    if action.get("due") and item.get("due") != action["due"]:
                        errors.append(f"{fixture.name}/{sid}: action due date changed for {action_id}")
                if not contract["time_semantics"]["status_mode"]:
                    errors.append(f"{fixture.name}/{sid}: action tracker must enable status_mode")
            else:
                proof_id = contract["data_binding"].get("proof_ref")
                proof = proofs.get(proof_id)
                if not proof:
                    errors.append(f"{fixture.name}/{sid}: temporal timeline missing bound proof")
                    continue
                source_items = sorted(proof.get("temporal_items", []), key=lambda x: (x.get("order", 10**9), x["id"]))
                expected_ids = [item["id"] for item in source_items]
                if compiled_ids != expected_ids:
                    errors.append(f"{fixture.name}/{sid}: temporal item IDs/order changed during compilation")
                for compiled, source in zip(compiled_items, source_items):
                    if compiled["label"] != source["label"] or compiled["gate"] != source.get("gate", False):
                        errors.append(f"{fixture.name}/{sid}: temporal item semantics changed for {source['id']}")
                    for key in ("date", "start", "end", "phase", "status"):
                        if source.get(key) is not None and compiled.get(key) != source.get(key):
                            errors.append(f"{fixture.name}/{sid}: temporal field={key} changed for {source['id']}")
                expected_sources = sorted(gather_sources(proof_id, proofs))
                if contract["data_binding"]["source_refs"] != expected_sources:
                    errors.append(f"{fixture.name}/{sid}: timeline source lineage changed")

            positions = [item["position"] for item in compiled_items]
            if positions != sorted(positions):
                errors.append(f"{fixture.name}/{sid}: timeline item positions are not monotonic")
            for item in compiled_items:
                box = item["box"]
                if box["x"] + box["w"] > 1 + 1e-9 or box["y"] + box["h"] > 1 + 1e-9:
                    errors.append(f"{fixture.name}/{sid}: timeline item={item['id']} exceeds local bounds")
            for i in range(len(compiled_items)):
                for j in range(i + 1, len(compiled_items)):
                    if _overlap(compiled_items[i]["box"], compiled_items[j]["box"]):
                        errors.append(f"{fixture.name}/{sid}: timeline item overlap {compiled_items[i]['id']} <-> {compiled_items[j]['id']}")

            if contract["fidelity"]["allow_synthetic_items"]:
                errors.append(f"{fixture.name}/{sid}: synthetic timeline items must remain forbidden")
            gate_mode = any(item.get("gate") for item in compiled_items)
            if contract["time_semantics"]["gate_mode"] != gate_mode:
                errors.append(f"{fixture.name}/{sid}: gate_mode does not match compiled items")
            if gate_mode and contract["style"]["gate_treatment"] == "none":
                errors.append(f"{fixture.name}/{sid}: gates exist but gate treatment is disabled")

    return errors, {"fixtures": len(fixture_dirs), "timelines": total, "kinds": sorted(kinds)}


def main() -> int:
    errors, stats = validate_all()
    if errors:
        print("FAIL timeline compiler")
        for error in errors:
            print(f"- {error}")
        return 1
    print("PASS timeline compiler")
    print(f"- fixtures={stats['fixtures']} timelines={stats['timelines']} kinds={','.join(stats['kinds'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
