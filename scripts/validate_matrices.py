#!/usr/bin/env python3
from __future__ import annotations

from compile_matrices import compile_fixture as compile_matrices
from compile_region_layouts import compile_fixture as compile_regions, gather_sources
from select_expressions import ROOT, load, select_fixture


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
            if "diagnostic" not in selection and selection["expression_family"] in {"comparison", "matrix"}
        }
        contracts, diagnostics = compile_matrices(fixture)
        if diagnostics:
            for diagnostic in diagnostics:
                errors.append(f"{fixture.name}: {diagnostic['code']}: {diagnostic['message']}")
            continue
        by_slide = {c["slide_id"]: c for c in contracts}
        if set(by_slide) != expected:
            errors.append(f"{fixture.name}: matrix contract slide set mismatch expected={sorted(expected)} actual={sorted(by_slide)}")

        region_contracts, region_diagnostics = compile_regions(fixture)
        if region_diagnostics:
            errors.append(f"{fixture.name}: region compiler diagnostics prevent matrix validation")
            continue
        regions_by_slide = {c["slide_id"]: c for c in region_contracts}
        proofs = {p["id"]: p for p in load(fixture / "proofs.json")}

        for sid, contract in by_slide.items():
            total += 1
            kinds.add(contract["matrix_kind"])
            strategies.add(contract["layout"]["strategy"])
            proof = proofs[contract["proof_id"]]
            available_regions = set(regions_by_slide[sid]["regions"])
            if not set(contract["region_bindings"]).issubset(available_regions):
                errors.append(f"{fixture.name}/{sid}: matrix contract binds to unavailable regions")
            if contract["data_binding"]["status"] != "resolved":
                errors.append(f"{fixture.name}/{sid}: matrix data should be resolved before rendering")
            expected_sources = sorted(gather_sources(proof["id"], proofs))
            if contract["data_binding"]["source_refs"] != expected_sources:
                errors.append(f"{fixture.name}/{sid}: matrix source lineage changed")

            if proof.get("comparison_model"):
                source = proof["comparison_model"]
                compiled = contract.get("comparison")
                if not compiled:
                    errors.append(f"{fixture.name}/{sid}: comparison proof compiled without comparison payload")
                    continue
                if compiled != source:
                    errors.append(f"{fixture.name}/{sid}: comparison dimensions/items/values changed during compilation")
                if contract["data_binding"]["mode"] != "comparison_model":
                    errors.append(f"{fixture.name}/{sid}: wrong comparison data binding mode")
                if proof["kind"] == "before_after":
                    if contract["layout"]["strategy"] != "split_comparison":
                        errors.append(f"{fixture.name}/{sid}: before_after comparison should use split_comparison")
                    expected_map = {
                        source["items"][0]["id"]: "primary",
                        source["items"][1]["id"]: "secondary",
                    }
                    actual_map = contract["layout"].get("split", {}).get("item_region_map")
                    if actual_map != expected_map:
                        errors.append(f"{fixture.name}/{sid}: before_after item-to-region mapping changed")
                else:
                    if contract["layout"]["strategy"] != "table_grid":
                        errors.append(f"{fixture.name}/{sid}: comparison model should use table_grid")
                    grid = contract["layout"].get("grid", {})
                    if grid.get("target_region") != "primary":
                        errors.append(f"{fixture.name}/{sid}: comparison grid must target primary region")

            if proof.get("risk_model"):
                source = proof["risk_model"]
                compiled = contract.get("risk")
                if not compiled:
                    errors.append(f"{fixture.name}/{sid}: risk proof compiled without risk payload")
                    continue
                if contract["data_binding"]["mode"] != "risk_model" or contract["layout"]["strategy"] != "risk_scatter":
                    errors.append(f"{fixture.name}/{sid}: risk model must compile as risk_scatter")
                if compiled["axes"]["x"] != source["axes"]["impact"] or compiled["axes"]["y"] != source["axes"]["probability"]:
                    errors.append(f"{fixture.name}/{sid}: risk axes changed during compilation")
                source_items = {item["id"]: item for item in source["items"]}
                compiled_items = {item["id"]: item for item in compiled["items"]}
                if set(source_items) != set(compiled_items):
                    errors.append(f"{fixture.name}/{sid}: risk item IDs changed during compilation")
                p_max = source["axes"]["probability"]["scale_max"]
                i_max = source["axes"]["impact"]["scale_max"]
                for item_id, source_item in source_items.items():
                    item = compiled_items[item_id]
                    for key, value in source_item.items():
                        if item.get(key) != value:
                            errors.append(f"{fixture.name}/{sid}: risk field={key} changed for item={item_id}")
                    expected_x = round((source_item["impact"] - 1) / max(1, i_max - 1), 6)
                    expected_y = round(1.0 - (source_item["probability"] - 1) / max(1, p_max - 1), 6)
                    if item["position"] != {"x": expected_x, "y": expected_y}:
                        errors.append(f"{fixture.name}/{sid}: risk position is not a deterministic transform of probability/impact")
                risk_plot = contract["layout"].get("risk_plot", {})
                if risk_plot.get("target_region") != "primary":
                    errors.append(f"{fixture.name}/{sid}: risk plot must target primary region")

            if contract["fidelity"]["allow_synthetic_items"] or contract["fidelity"]["allow_synthetic_dimensions"]:
                errors.append(f"{fixture.name}/{sid}: synthetic matrix content must remain forbidden")

    return errors, {
        "fixtures": len(fixture_dirs),
        "matrices": total,
        "kinds": sorted(kinds),
        "strategies": sorted(strategies),
    }


def main() -> int:
    errors, stats = validate_all()
    if errors:
        print("FAIL matrix compiler")
        for error in errors:
            print(f"- {error}")
        return 1
    print("PASS matrix compiler")
    print(f"- fixtures={stats['fixtures']} matrices={stats['matrices']}")
    print(f"- kinds={','.join(stats['kinds'])}")
    print(f"- strategies={','.join(stats['strategies'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
