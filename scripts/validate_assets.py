#!/usr/bin/env python3
from __future__ import annotations

from compile_assets import SUPPORTED, _proof_closure, compile_fixture as compile_assets
from compile_region_layouts import compile_fixture as compile_regions
from select_expressions import ROOT, load, select_fixture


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
            if "diagnostic" not in selection and selection["expression_id"] in SUPPORTED
        }
        contracts, diagnostics = compile_assets(fixture)
        if diagnostics:
            for diagnostic in diagnostics:
                errors.append(f"{fixture.name}: {diagnostic['code']}: {diagnostic['message']}")
            continue
        by_slide = {c["slide_id"]: c for c in contracts}
        if set(by_slide) != expected:
            errors.append(f"{fixture.name}: asset contract slide set mismatch expected={sorted(expected)} actual={sorted(by_slide)}")

        region_contracts, region_diagnostics = compile_regions(fixture)
        if region_diagnostics:
            errors.append(f"{fixture.name}: region compiler diagnostics prevent asset validation")
            continue
        regions_by_slide = {c["slide_id"]: c for c in region_contracts}
        slides = {s["id"]: s for s in load(fixture / "slides.json")}
        proofs = {p["id"]: p for p in load(fixture / "proofs.json")}
        sources = {s["id"]: s for s in load(fixture / "sources.json")}

        for sid, contract in by_slide.items():
            total += 1
            kinds.add(contract["asset_kind"])
            slide = slides[sid]
            available_regions = set(regions_by_slide[sid]["regions"])
            if not set(contract["region_bindings"]).issubset(available_regions):
                errors.append(f"{fixture.name}/{sid}: asset contract binds to unavailable regions")
            if contract["fit"]["target_region"] != "primary":
                errors.append(f"{fixture.name}/{sid}: factual visual asset must bind to primary region")

            source_ref = contract["asset_binding"]["source_ref"]
            source = sources.get(source_ref)
            if not source or source.get("type") != "image":
                errors.append(f"{fixture.name}/{sid}: asset binding is not backed by an image source")
                continue
            if contract["asset_binding"]["origin"] != source.get("origin", {}):
                errors.append(f"{fixture.name}/{sid}: asset origin changed during compilation")
            if contract["asset_binding"]["verified"] != bool(source.get("trust", {}).get("verified")):
                errors.append(f"{fixture.name}/{sid}: asset trust verification changed")
            if contract["asset_binding"]["attribution_required"] != bool(source.get("rights", {}).get("attribution_required", False)):
                errors.append(f"{fixture.name}/{sid}: asset attribution policy changed")

            closure = _proof_closure(slide.get("proof_refs", []), proofs)
            closure_ids = {p["id"] for p in closure}
            if contract["semantic_proof_ref"] not in slide.get("proof_refs", []):
                errors.append(f"{fixture.name}/{sid}: semantic proof ref is not directly attached to slide")
            if contract["asset_proof_ref"] not in closure_ids:
                errors.append(f"{fixture.name}/{sid}: asset proof is outside semantic proof lineage")
            asset_proof = proofs[contract["asset_proof_ref"]]
            if source_ref not in asset_proof.get("source_refs", []):
                errors.append(f"{fixture.name}/{sid}: asset proof does not directly own bound source")

            fidelity = asset_proof.get("fidelity", {})
            if contract["transforms"]["allowed"] != list(dict.fromkeys(fidelity.get("allowed_transform", []))):
                errors.append(f"{fixture.name}/{sid}: allowed asset transforms changed")
            if contract["transforms"]["forbidden"] != list(dict.fromkeys(fidelity.get("forbidden_transform", []))):
                errors.append(f"{fixture.name}/{sid}: forbidden asset transforms changed")
            if contract["fidelity"]["preserve_values"] != fidelity.get("preserve_values", "not_applicable"):
                errors.append(f"{fixture.name}/{sid}: asset preserve_values policy changed")
            if contract["generated_replacement"]["allowed"]:
                errors.append(f"{fixture.name}/{sid}: factual/branded asset may not be replaced by generated imagery")

            if contract["expression_id"] == "source-figure":
                if contract["fit"]["mode"] != "contain" or contract["fit"]["focal_policy"] != "preserve_full_asset":
                    errors.append(f"{fixture.name}/{sid}: source figure must preserve full figure geometry")
                if "alter_axis" in fidelity.get("forbidden_transform", []) and "alter_axis" not in contract["transforms"]["forbidden"]:
                    errors.append(f"{fixture.name}/{sid}: source figure lost axis-protection rule")
            elif contract["expression_id"] == "demo-screenshot":
                if contract["fit"]["mode"] != "contain" or contract["fit"]["focal_policy"] != "preserve_interface_content":
                    errors.append(f"{fixture.name}/{sid}: screenshot must preserve interface content")
            elif contract["expression_id"] == "product-hero":
                primary = regions_by_slide[sid]["regions"]["primary"]
                full = primary["x"] == 0 and primary["y"] == 0 and primary["w"] == 1 and primary["h"] == 1
                expected_mode = "full_bleed" if full else "cover"
                if contract["fit"]["mode"] != expected_mode or contract["fit"]["focal_policy"] != "preserve_product_geometry":
                    errors.append(f"{fixture.name}/{sid}: product hero fit does not preserve product geometry/full-bleed intent")

    return errors, {"fixtures": len(fixture_dirs), "assets": total, "kinds": sorted(kinds)}


def main() -> int:
    errors, stats = validate_all()
    if errors:
        print("FAIL asset compiler")
        for error in errors:
            print(f"- {error}")
        return 1
    print("PASS asset compiler")
    print(f"- fixtures={stats['fixtures']} assets={stats['assets']} kinds={','.join(stats['kinds'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
