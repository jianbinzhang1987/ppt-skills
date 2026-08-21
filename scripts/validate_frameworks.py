#!/usr/bin/env python3
from __future__ import annotations

from compile_frameworks import compile_fixture as compile_frameworks
from compile_region_layouts import compile_fixture as compile_regions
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
            if "diagnostic" not in selection and selection["expression_id"] == "evaluation-framework"
        }
        contracts, diagnostics = compile_frameworks(fixture)
        if diagnostics:
            for diagnostic in diagnostics:
                errors.append(f"{fixture.name}: {diagnostic['code']}: {diagnostic['message']}")
            continue
        by_slide = {c["slide_id"]: c for c in contracts}
        if set(by_slide) != expected:
            errors.append(
                f"{fixture.name}: framework contract slide set mismatch "
                f"expected={sorted(expected)} actual={sorted(by_slide)}"
            )

        region_contracts, region_diagnostics = compile_regions(fixture)
        if region_diagnostics:
            errors.append(f"{fixture.name}: region compiler diagnostics prevent framework validation")
            continue
        regions_by_slide = {c["slide_id"]: c for c in region_contracts}
        slides = {s["id"]: s for s in load(fixture / "slides.json")}
        proofs = {p["id"]: p for p in load(fixture / "proofs.json")}
        actions_path = fixture / "actions.json"
        actions = {a["id"]: a for a in load(actions_path)} if actions_path.exists() else {}

        for sid, contract in by_slide.items():
            total += 1
            kinds.add(contract["framework_kind"])
            slide = slides[sid]
            if contract["target_region"] != "primary":
                errors.append(f"{fixture.name}/{sid}: framework must target primary region")
            if sid not in regions_by_slide or "primary" not in regions_by_slide[sid]["regions"]:
                errors.append(f"{fixture.name}/{sid}: framework slide has no primary region")
            if contract["fidelity"]["allow_inferred_items"]:
                errors.append(f"{fixture.name}/{sid}: framework inferred items must remain forbidden")

            source_mode = contract["fidelity"].get("source_mode")
            items = contract["items"]
            if source_mode == "actions":
                action_refs = slide.get("action_refs", [])
                if [item["id"] for item in items] != action_refs:
                    errors.append(f"{fixture.name}/{sid}: framework action IDs/order changed")
                for item, action_ref in zip(items, action_refs):
                    action = actions[action_ref]
                    if item["label"] != action["text"]:
                        errors.append(f"{fixture.name}/{sid}: action label changed for {action_ref}")
                    if item.get("status") != action.get("status"):
                        errors.append(f"{fixture.name}/{sid}: action status changed for {action_ref}")
                    expected_owner = ", ".join(action.get("owners", []))
                    if item.get("owner") != expected_owner:
                        errors.append(f"{fixture.name}/{sid}: action owner changed for {action_ref}")
                    if action.get("priority") is not None and item.get("priority") != action.get("priority"):
                        errors.append(f"{fixture.name}/{sid}: action priority changed for {action_ref}")
            elif source_mode == "proof_items":
                proof_id = contract.get("proof_id")
                proof = proofs.get(proof_id)
                if not proof or not proof.get("framework_items"):
                    errors.append(f"{fixture.name}/{sid}: proof-backed framework lost framework_items source")
                else:
                    source_items = sorted(proof["framework_items"], key=lambda x: x.get("priority", 99))
                    if [item["id"] for item in items] != [item["id"] for item in source_items]:
                        errors.append(f"{fixture.name}/{sid}: framework item IDs/order changed")
                    for compiled, source in zip(items, source_items):
                        if compiled["label"] != source["label"]:
                            errors.append(f"{fixture.name}/{sid}: framework label changed for {source['id']}")
                        if source.get("description") is not None and compiled.get("description") != source["description"]:
                            errors.append(f"{fixture.name}/{sid}: framework description changed for {source['id']}")
                        if source.get("priority") is not None and compiled.get("priority") != str(source["priority"]):
                            errors.append(f"{fixture.name}/{sid}: framework priority changed for {source['id']}")
            else:
                errors.append(f"{fixture.name}/{sid}: framework has unsupported source_mode={source_mode}")

            boxes = contract["local_layout"]["item_boxes"]
            if len(boxes) != len(items):
                errors.append(f"{fixture.name}/{sid}: framework item/box count mismatch")
            for box in boxes:
                if box["x"] + box["w"] > 1 + 1e-9 or box["y"] + box["h"] > 1 + 1e-9:
                    errors.append(f"{fixture.name}/{sid}: framework box exceeds local primary-region bounds")
            for i in range(len(boxes)):
                for j in range(i + 1, len(boxes)):
                    if _overlap(boxes[i], boxes[j]):
                        errors.append(f"{fixture.name}/{sid}: framework item boxes overlap")

    return errors, {"fixtures": len(fixture_dirs), "frameworks": total, "kinds": sorted(kinds)}


def main() -> int:
    errors, stats = validate_all()
    if errors:
        print("FAIL framework compiler")
        for error in errors:
            print(f"- {error}")
        return 1
    print("PASS framework compiler")
    print(f"- fixtures={stats['fixtures']} frameworks={stats['frameworks']} kinds={','.join(stats['kinds'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
