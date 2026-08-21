#!/usr/bin/env python3
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path

from jsonschema import Draft202012Validator

from compile_region_layouts import gather_sources
from diagnostics import make_diagnostic
from project_design import require_project_brand
from select_expressions import ROOT, load, select_fixture


def _box(x, y, w, h):
    return {"x": x, "y": y, "w": w, "h": h}


def compile_fixture(fixture: Path):
    selections = {x["slide_id"]: x for x in select_fixture(fixture)}
    slides = {x["id"]: x for x in load(fixture / "slides.json")}
    proofs = {x["id"]: x for x in load(fixture / "proofs.json")}
    brand = require_project_brand(fixture)
    deck = load(fixture / "deck-brief.json")
    validator = Draft202012Validator(load(ROOT / "schemas" / "metric-contract.schema.json"))

    contracts = []
    diagnostics = []
    metric_scale = brand.get("visual_grammar", {}).get("hierarchy", {}).get("metric_scale", "large")

    for sid, selection in selections.items():
        if "diagnostic" in selection or selection["expression_id"] != "hero-metric":
            continue
        slide = slides[sid]
        candidates = [
            proofs[r] for r in slide.get("proof_refs", [])
            if r in proofs and proofs[r]["family"] == "quantitative" and proofs[r]["kind"] in {"metric", "benchmark"}
        ]
        if not candidates:
            diagnostics.append(make_diagnostic(
                code="PROOF_EXPRESSION_MISMATCH",
                severity="error",
                owner="proof",
                message="Hero metric expression requires a quantitative metric/benchmark proof.",
                artifact={"deck_id": deck["deck_id"], "slide_id": sid},
                details={"proof_refs": slide.get("proof_refs", [])},
                repair={"strategy": "repair_proof", "target_owner": "proof", "notes": "Attach a metric/benchmark proof or select another expression."},
            ))
            continue
        proof = candidates[0]
        stats = proof.get("statistics", {})
        ci = stats.get("confidence_interval")
        resolved = stats.get("estimate") is not None
        uncertainty = proof.get("uncertainty", {})
        level = uncertainty.get("level", "none")
        if ci:
            representation = "interval"
        elif level in {"medium", "high"}:
            representation = "note"
        else:
            representation = "none"

        contract = {
            "schema_version": "0.1.0",
            "slide_id": sid,
            "target_region": "primary",
            "expression_id": "hero-metric",
            "proof_id": proof["id"],
            "metric_kind": "effect_size" if proof["kind"] == "metric" and stats else "benchmark",
            "data_binding": {
                "mode": "statistics" if resolved else "proof_ref",
                "proof_ref": proof["id"],
                "source_refs": sorted(gather_sources(proof["id"], proofs)),
                "status": "resolved" if resolved else "semantic_only",
            },
            "uncertainty": {
                "level": level,
                "representation": representation,
                "required": representation in {"interval", "note"},
                **({"confidence_interval": copy.deepcopy(ci)} if ci else {}),
            },
            "layout": {
                "value_box": _box(0.12, 0.12, 0.76, 0.34),
                "support_box": _box(0.18, 0.66, 0.64, 0.18),
                **({"interval_box": _box(0.22, 0.52, 0.56, 0.08)} if ci else {}),
            },
            "style": {
                "metric_scale": metric_scale,
                "label_mode": "statistical" if stats else ("benchmark" if proof.get("benchmark") else "minimal"),
            },
            "fidelity": {
                "preserve_values": proof.get("fidelity", {}).get("preserve_values", "normal"),
                "allow_synthetic_value": False,
            },
        }
        if resolved:
            contract["value"] = {"value": stats["estimate"]}
            if stats.get("unit"):
                contract["value"]["unit"] = stats["unit"]
        if proof.get("benchmark"):
            benchmark = proof["benchmark"]
            contract["benchmark"] = {
                **({"type": benchmark["type"]} if benchmark.get("type") else {}),
                **({"label": benchmark["label"]} if benchmark.get("label") else {}),
                **({"value": benchmark["value"]} if "value" in benchmark else {}),
            }

        for err in validator.iter_errors(contract):
            where = ".".join(str(x) for x in err.absolute_path) or "<root>"
            diagnostics.append(make_diagnostic(
                code="PROOF_EXPRESSION_MISMATCH",
                severity="error",
                owner="visual",
                message="Compiled metric contract failed schema validation.",
                artifact={"deck_id": deck["deck_id"], "slide_id": sid, "proof_id": proof["id"]},
                details={"schema_path": where, "schema_error": err.message},
                repair={"strategy": "repair_proof", "target_owner": "proof", "notes": "Repair metric proof/statistics semantics or metric compiler mapping."},
            ))
        contracts.append(contract)

    return contracts, diagnostics


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("fixture", nargs="?", default="fixtures/academic-research")
    args = ap.parse_args()
    fixture = Path(args.fixture)
    if not fixture.is_absolute():
        fixture = ROOT / fixture
    contracts, diagnostics = compile_fixture(fixture)
    if diagnostics:
        print("FAIL metric compile")
        for diagnostic in diagnostics:
            print(json.dumps(diagnostic, ensure_ascii=False))
        return 1
    print(json.dumps(contracts, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
