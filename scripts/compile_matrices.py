#!/usr/bin/env python3
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path

from jsonschema import Draft202012Validator

from compile_region_layouts import compile_fixture as compile_regions, gather_sources
from diagnostics import make_diagnostic
from project_design import require_project_brand
from select_expressions import ROOT, load, select_fixture


SUPPORTED = {"comparison-matrix", "risk-matrix"}


def _box(x, y, w, h):
    return {"x": x, "y": y, "w": w, "h": h}


def _comparison_kind(proof):
    preferred = " ".join(proof.get("preferred_expressions", [])).lower()
    if proof["kind"] == "tradeoff":
        return "weighted_scorecard"
    if proof["kind"] == "before_after":
        return "before_after"
    if "segment" in preferred:
        return "segment_comparison"
    return "capability_comparison"


def _risk_items(model):
    p_max = model["axes"]["probability"]["scale_max"]
    i_max = model["axes"]["impact"]["scale_max"]
    result = []
    for item in model["items"]:
        compiled = copy.deepcopy(item)
        compiled["position"] = {
            "x": round((item["impact"] - 1) / max(1, i_max - 1), 6),
            "y": round(1.0 - (item["probability"] - 1) / max(1, p_max - 1), 6),
        }
        result.append(compiled)
    return result


def compile_fixture(fixture: Path):
    selections = {x["slide_id"]: x for x in select_fixture(fixture)}
    slides = {x["id"]: x for x in load(fixture / "slides.json")}
    proofs_by_id = {x["id"]: x for x in load(fixture / "proofs.json")}
    brand = require_project_brand(fixture)
    deck = load(fixture / "deck-brief.json")
    validator = Draft202012Validator(load(ROOT / "schemas" / "matrix-contract.schema.json"))
    region_contracts, region_diagnostics = compile_regions(fixture)
    region_by_slide = {x["slide_id"]: x for x in region_contracts}

    contracts = []
    diagnostics = list(region_diagnostics)
    table_style = brand.get("data_visualization", {}).get("tables", {})

    for sid, selection in selections.items():
        if "diagnostic" in selection or selection["expression_family"] not in {"comparison", "matrix"}:
            continue
        expression_id = selection["expression_id"]
        if expression_id not in SUPPORTED:
            diagnostics.append(make_diagnostic(
                code="PROOF_EXPRESSION_MISMATCH",
                severity="error",
                owner="visual",
                message="Selected comparison/matrix expression has no internal compiler mapping.",
                artifact={"deck_id": deck["deck_id"], "slide_id": sid},
                details={"expression_id": expression_id},
                repair={"strategy": "reselect_expression", "target_owner": "visual", "notes": "Choose comparison-matrix/risk-matrix or add a compiler mapping."},
            ))
            continue

        slide = slides[sid]
        proof_candidates = [
            proofs_by_id[r]
            for r in slide.get("proof_refs", [])
            if r in proofs_by_id and (proofs_by_id[r].get("comparison_model") or proofs_by_id[r].get("risk_model"))
        ]
        if not proof_candidates:
            diagnostics.append(make_diagnostic(
                code="PROOF_UNGROUNDED",
                severity="error",
                owner="proof",
                message="Comparison/matrix expression requires structured comparison_model or risk_model data.",
                artifact={"deck_id": deck["deck_id"], "slide_id": sid},
                details={"proof_refs": slide.get("proof_refs", []), "expression_id": expression_id},
                repair={"strategy": "repair_proof", "target_owner": "proof", "notes": "Resolve dimensions/items or risk axes/items explicitly; do not let the renderer invent rows, columns, or risks."},
            ))
            continue
        proof = proof_candidates[0]
        region_contract = region_by_slide.get(sid)
        available_regions = set(region_contract.get("regions", {})) if region_contract else set()
        if "primary" not in available_regions:
            diagnostics.append(make_diagnostic(
                code="NO_LAYOUT_FIT",
                severity="error",
                owner="layout",
                message="Comparison/matrix compiler requires at least a primary slide region.",
                artifact={"deck_id": deck["deck_id"], "slide_id": sid},
                details={"available_regions": sorted(available_regions)},
                repair={"strategy": "fallback_variant", "target_owner": "layout", "notes": "Select a region layout with a primary expression region."},
            ))
            continue

        source_refs = sorted(gather_sources(proof["id"], proofs_by_id))
        contract = {
            "schema_version": "0.1.0",
            "slide_id": sid,
            "expression_id": expression_id,
            "proof_id": proof["id"],
            "matrix_kind": "risk_matrix" if proof.get("risk_model") else _comparison_kind(proof),
            "region_bindings": {},
            "data_binding": {
                "mode": "risk_model" if proof.get("risk_model") else "comparison_model",
                "proof_ref": proof["id"],
                "source_refs": source_refs,
                "status": "resolved",
            },
            "layout": {},
            "style": {
                "vertical_rules": table_style.get("vertical_rules", False),
                "zebra_rows": table_style.get("zebra_rows", False),
                "header_style": table_style.get("header_style", "quiet_fill"),
                "semantic_color_usage": "medium" if proof.get("risk_model") else "low",
            },
            "fidelity": {
                "preserve_dimensions": True,
                "preserve_items": True,
                "preserve_values": True,
                "allow_synthetic_items": False,
                "allow_synthetic_dimensions": False,
            },
        }

        if proof.get("risk_model"):
            model = proof["risk_model"]
            contract["risk"] = {
                "axes": {
                    "x": copy.deepcopy(model["axes"]["impact"]),
                    "y": copy.deepcopy(model["axes"]["probability"]),
                },
                "items": _risk_items(model),
            }
            contract["region_bindings"]["primary"] = {"content": "risk_plot", "required": True}
            mitigation_region = "secondary" if "secondary" in available_regions else ("tertiary" if "tertiary" in available_regions else None)
            if mitigation_region:
                contract["region_bindings"][mitigation_region] = {"content": "mitigation_list", "required": False}
            contract["layout"] = {
                "strategy": "risk_scatter",
                "risk_plot": {
                    "target_region": "primary",
                    "box": _box(0.08, 0.08, 0.84, 0.82),
                    **({"mitigation_region": mitigation_region} if mitigation_region else {}),
                },
            }
        else:
            model = proof["comparison_model"]
            contract["comparison"] = copy.deepcopy(model)
            split_possible = proof["kind"] == "before_after" and {"primary", "secondary"}.issubset(available_regions) and len(model["items"]) == 2
            if split_possible:
                first, second = model["items"][0], model["items"][1]
                contract["region_bindings"]["primary"] = {"content": f"item:{first['id']}", "required": True}
                contract["region_bindings"]["secondary"] = {"content": f"item:{second['id']}", "required": True}
                dimension_region = "tertiary" if "tertiary" in available_regions else None
                if dimension_region:
                    contract["region_bindings"][dimension_region] = {"content": "dimension_tradeoffs", "required": False}
                contract["layout"] = {
                    "strategy": "split_comparison",
                    "split": {
                        "item_region_map": {first["id"]: "primary", second["id"]: "secondary"},
                        **({"dimension_region": dimension_region} if dimension_region else {}),
                    },
                }
            else:
                contract["region_bindings"]["primary"] = {"content": "comparison_grid", "required": True}
                if "secondary" in available_regions:
                    contract["region_bindings"]["secondary"] = {"content": "primary_takeaway", "required": False}
                contract["layout"] = {
                    "strategy": "table_grid",
                    "grid": {
                        "target_region": "primary",
                        "box": _box(0.02, 0.02, 0.96, 0.94),
                        "label_column_width": 0.20,
                        "header_height": 0.16,
                    },
                }

        for err in validator.iter_errors(contract):
            where = ".".join(str(x) for x in err.absolute_path) or "<root>"
            diagnostics.append(make_diagnostic(
                code="PROOF_EXPRESSION_MISMATCH",
                severity="error",
                owner="visual",
                message="Compiled comparison/matrix contract failed schema validation.",
                artifact={"deck_id": deck["deck_id"], "slide_id": sid, "proof_id": proof["id"]},
                details={"schema_path": where, "schema_error": err.message},
                repair={"strategy": "repair_proof", "target_owner": "proof", "notes": "Repair comparison/risk semantics or matrix compiler mapping."},
            ))
        contracts.append(contract)

    return contracts, diagnostics


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("fixture", nargs="?", default="fixtures/ceo-strategy")
    args = ap.parse_args()
    fixture = Path(args.fixture)
    if not fixture.is_absolute():
        fixture = ROOT / fixture
    contracts, diagnostics = compile_fixture(fixture)
    if diagnostics:
        print("FAIL matrix compile")
        for diagnostic in diagnostics:
            print(json.dumps(diagnostic, ensure_ascii=False))
        return 1
    print(json.dumps(contracts, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
