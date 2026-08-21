#!/usr/bin/env python3
from __future__ import annotations

from compile_documents import compile_fixture as compile_documents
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

    for fixture in fixture_dirs:
        selections = {x["slide_id"]: x for x in select_fixture(fixture)}
        expected = {
            sid for sid, selection in selections.items()
            if "diagnostic" not in selection and selection["expression_id"] == "document-evidence"
        }
        contracts, diagnostics = compile_documents(fixture)
        if diagnostics:
            for diagnostic in diagnostics:
                errors.append(f"{fixture.name}: {diagnostic['code']}: {diagnostic['message']}")
            continue
        by_slide = {c["slide_id"]: c for c in contracts}
        if set(by_slide) != expected:
            errors.append(
                f"{fixture.name}: document contract slide set mismatch "
                f"expected={sorted(expected)} actual={sorted(by_slide)}"
            )

        region_contracts, region_diagnostics = compile_regions(fixture)
        if region_diagnostics:
            errors.append(f"{fixture.name}: region compiler diagnostics prevent document validation")
            continue
        regions_by_slide = {c["slide_id"]: c for c in region_contracts}
        slides = {s["id"]: s for s in load(fixture / "slides.json")}
        proofs = {p["id"]: p for p in load(fixture / "proofs.json")}
        sources = {s["id"]: s for s in load(fixture / "sources.json")}

        for sid, contract in by_slide.items():
            total += 1
            kinds.add(contract["document_kind"])
            if contract["target_region"] != "primary":
                errors.append(f"{fixture.name}/{sid}: document evidence must target primary region")
            if sid not in regions_by_slide or "primary" not in regions_by_slide[sid]["regions"]:
                errors.append(f"{fixture.name}/{sid}: document slide has no primary region")

            slide = slides[sid]
            proof_id = contract.get("proof_id")
            proof = proofs.get(proof_id)
            if not proof or proof["family"] != "documentary":
                errors.append(f"{fixture.name}/{sid}: document contract lost documentary proof binding")
                continue
            if proof_id not in slide.get("proof_refs", []):
                errors.append(f"{fixture.name}/{sid}: document proof is not attached to slide")

            expected_sources = sorted(gather_sources(proof_id, proofs))
            binding = contract["data_binding"]
            if binding["source_refs"] != expected_sources:
                errors.append(f"{fixture.name}/{sid}: document source lineage changed")
            if binding["status"] != "semantic_only":
                errors.append(f"{fixture.name}/{sid}: document contract must remain semantic_only before Source Resolver")
            if binding.get("proof_ref") != proof_id:
                errors.append(f"{fixture.name}/{sid}: document proof_ref changed")

            entries = contract["entries"]
            if [entry["source_ref"] for entry in entries] != expected_sources:
                errors.append(f"{fixture.name}/{sid}: citation entry order/source refs changed")
            for entry in entries:
                source = sources.get(entry["source_ref"])
                if not source:
                    errors.append(f"{fixture.name}/{sid}: document entry references unknown source")
                    continue
                if entry["mode"] != "citation":
                    errors.append(f"{fixture.name}/{sid}: unresolved document entries may only be citation locators")
                if entry.get("text"):
                    errors.append(f"{fixture.name}/{sid}: document compiler invented text before Source Resolver")
                locator = source.get("locator", {})
                expected_locator = ", ".join(f"{k}:{v}" for k, v in locator.items()) if locator else None
                if expected_locator and entry.get("locator") != expected_locator:
                    errors.append(f"{fixture.name}/{sid}: document locator changed for {entry['source_ref']}")

            fidelity = contract["fidelity"]
            if fidelity["allow_invented_quotes"] or fidelity["allow_invented_citations"]:
                errors.append(f"{fixture.name}/{sid}: document fabrication must remain forbidden")
            if not fidelity.get("requires_source_resolution_for_excerpt"):
                errors.append(f"{fixture.name}/{sid}: document excerpt must require Source Resolver")

            content_box = contract.get("local_layout", {}).get("content")
            if content_box and (
                content_box["x"] + content_box["w"] > 1 + 1e-9
                or content_box["y"] + content_box["h"] > 1 + 1e-9
            ):
                errors.append(f"{fixture.name}/{sid}: document local content box exceeds primary-region bounds")

    return errors, {"fixtures": len(fixture_dirs), "documents": total, "kinds": sorted(kinds)}


def main() -> int:
    errors, stats = validate_all()
    if errors:
        print("FAIL document compiler")
        for error in errors:
            print(f"- {error}")
        return 1
    print("PASS document compiler")
    print(f"- fixtures={stats['fixtures']} documents={stats['documents']} kinds={','.join(stats['kinds'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
