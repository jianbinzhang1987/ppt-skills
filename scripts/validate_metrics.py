#!/usr/bin/env python3
from __future__ import annotations

from compile_metrics import compile_fixture as compile_metrics
from compile_region_layouts import compile_fixture as compile_regions, gather_sources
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
    resolved = 0
    semantic_only = 0

    for fixture in fixture_dirs:
        selections = {x["slide_id"]: x for x in select_fixture(fixture)}
        expected = {
            sid for sid, selection in selections.items()
            if "diagnostic" not in selection and selection["expression_id"] == "hero-metric"
        }
        contracts, diagnostics = compile_metrics(fixture)
        if diagnostics:
            for diagnostic in diagnostics:
                errors.append(f"{fixture.name}: {diagnostic['code']}: {diagnostic['message']}")
            continue
        by_slide = {c["slide_id"]: c for c in contracts}
        if set(by_slide) != expected:
            errors.append(f"{fixture.name}: metric contract slide set mismatch expected={sorted(expected)} actual={sorted(by_slide)}")

        region_contracts, region_diagnostics = compile_regions(fixture)
        if region_diagnostics:
            errors.append(f"{fixture.name}: region compiler diagnostics prevent metric validation")
            continue
        regions_by_slide = {c["slide_id"]: c for c in region_contracts}
        proofs = {p["id"]: p for p in load(fixture / "proofs.json")}

        for sid, contract in by_slide.items():
            total += 1
            proof = proofs[contract["proof_id"]]
            if sid not in regions_by_slide or "primary" not in regions_by_slide[sid]["regions"]:
                errors.append(f"{fixture.name}/{sid}: metric slide has no primary region")
            if contract["target_region"] != "primary":
                errors.append(f"{fixture.name}/{sid}: hero metric must target primary region")
            if contract["data_binding"]["source_refs"] != sorted(gather_sources(proof["id"], proofs)):
                errors.append(f"{fixture.name}/{sid}: metric source lineage changed")

            status = contract["data_binding"]["status"]
            stats = proof.get("statistics", {})
            if stats.get("estimate") is not None:
                resolved += 1
                if status != "resolved" or "value" not in contract:
                    errors.append(f"{fixture.name}/{sid}: statistical metric should be resolved")
                elif contract["value"]["value"] != stats["estimate"] or contract["value"].get("unit") != stats.get("unit"):
                    errors.append(f"{fixture.name}/{sid}: resolved metric value/unit changed")
                ci = stats.get("confidence_interval")
                if ci:
                    if contract["uncertainty"].get("confidence_interval") != ci:
                        errors.append(f"{fixture.name}/{sid}: confidence interval changed")
                    if contract["uncertainty"]["representation"] != "interval" or "interval_box" not in contract["layout"]:
                        errors.append(f"{fixture.name}/{sid}: confidence interval must remain visibly represented")
            else:
                semantic_only += 1
                if status != "semantic_only" or "value" in contract:
                    errors.append(f"{fixture.name}/{sid}: unresolved metric must not invent a value")

            if contract["fidelity"]["allow_synthetic_value"]:
                errors.append(f"{fixture.name}/{sid}: synthetic metric values must remain forbidden")
            if contract["fidelity"]["preserve_values"] != proof.get("fidelity", {}).get("preserve_values", "normal"):
                errors.append(f"{fixture.name}/{sid}: metric preserve_values policy changed")

            boxes = [contract["layout"]["value_box"], contract["layout"]["support_box"]]
            if contract["layout"].get("interval_box"):
                boxes.append(contract["layout"]["interval_box"])
            for box in boxes:
                if box["x"] + box["w"] > 1 + 1e-9 or box["y"] + box["h"] > 1 + 1e-9:
                    errors.append(f"{fixture.name}/{sid}: metric local box exceeds primary-region bounds")
            for i in range(len(boxes)):
                for j in range(i + 1, len(boxes)):
                    if _overlap(boxes[i], boxes[j]):
                        errors.append(f"{fixture.name}/{sid}: metric local boxes overlap")

    return errors, {
        "fixtures": len(fixture_dirs),
        "metrics": total,
        "resolved": resolved,
        "semantic_only": semantic_only,
    }


def main() -> int:
    errors, stats = validate_all()
    if errors:
        print("FAIL metric compiler")
        for error in errors:
            print(f"- {error}")
        return 1
    print("PASS metric compiler")
    print(
        f"- fixtures={stats['fixtures']} metrics={stats['metrics']} "
        f"resolved={stats['resolved']} semantic_only={stats['semantic_only']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
