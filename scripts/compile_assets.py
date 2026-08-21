#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from jsonschema import Draft202012Validator

from compile_region_layouts import compile_fixture as compile_regions
from diagnostics import make_diagnostic
from select_expressions import ROOT, load, select_fixture


SUPPORTED = {"source-figure", "demo-screenshot", "product-hero"}


def _proof_closure(start_refs, proofs_by_id):
    ordered = []
    seen = set()

    def visit(proof_id):
        if proof_id in seen or proof_id not in proofs_by_id:
            return
        seen.add(proof_id)
        proof = proofs_by_id[proof_id]
        ordered.append(proof)
        for ref in proof.get("evidence_refs", []):
            visit(ref)

    for ref in start_refs:
        visit(ref)
    return ordered


def _pick_image_source(expression_id, sources):
    images = [source for source in sources if source.get("type") == "image"]
    if not images:
        return None

    def score(source):
        text = " ".join([
            source.get("id", ""),
            source.get("title", ""),
            str(source.get("locator", {})),
            str(source.get("origin", {})),
        ]).lower()
        if expression_id == "source-figure":
            bonus = 3 if ("figure" in text or source.get("locator", {}).get("figure") is not None) else 0
        elif expression_id == "demo-screenshot":
            bonus = 3 if any(token in text for token in ("capture", "screenshot", "demo")) else 0
        else:
            bonus = 3 if any(token in text for token in ("render", "product")) else 0
        trust = {"authoritative": 3, "high": 2, "medium": 1, "low": 0}.get(source.get("trust", {}).get("level"), 0)
        verified = 1 if source.get("trust", {}).get("verified") else 0
        return bonus, trust, verified, source.get("id", "")

    return max(images, key=score)


def _find_asset_proof(source_ref, closure):
    direct = [proof for proof in closure if source_ref in proof.get("source_refs", [])]
    if not direct:
        return None
    direct.sort(
        key=lambda proof: (
            1 if proof.get("fidelity", {}).get("mode") == "preserve_source" else 0,
            1 if proof.get("mode") == "direct" else 0,
            proof["id"],
        ),
        reverse=True,
    )
    return direct[0]


def _asset_kind(expression_id):
    return {
        "source-figure": "source_figure",
        "demo-screenshot": "screenshot",
        "product-hero": "product_render",
    }[expression_id]


def _fit_policy(expression_id, region_contract, allowed):
    primary = region_contract.get("regions", {}).get("primary", {})
    is_full = all(abs(primary.get(k, 0) - v) < 1e-9 for k, v in {"x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0}.items())
    if expression_id == "source-figure":
        return {"target_region": "primary", "mode": "contain", "focal_policy": "preserve_full_asset", "background_removal": False}
    if expression_id == "demo-screenshot":
        return {"target_region": "primary", "mode": "contain", "focal_policy": "preserve_interface_content", "background_removal": False}
    return {
        "target_region": "primary",
        "mode": "full_bleed" if is_full else "cover",
        "focal_policy": "preserve_product_geometry",
        "background_removal": "background_removal" in allowed,
    }


def compile_fixture(fixture: Path):
    selections = {x["slide_id"]: x for x in select_fixture(fixture)}
    slides = {x["id"]: x for x in load(fixture / "slides.json")}
    proofs_by_id = {x["id"]: x for x in load(fixture / "proofs.json")}
    sources_by_id = {x["id"]: x for x in load(fixture / "sources.json")}
    deck = load(fixture / "deck-brief.json")
    region_contracts, region_diagnostics = compile_regions(fixture)
    regions_by_slide = {x["slide_id"]: x for x in region_contracts}
    validator = Draft202012Validator(load(ROOT / "schemas" / "asset-contract.schema.json"))

    contracts = []
    diagnostics = list(region_diagnostics)
    for sid, selection in selections.items():
        if "diagnostic" in selection or selection["expression_id"] not in SUPPORTED:
            continue
        expression_id = selection["expression_id"]
        slide = slides[sid]
        semantic_refs = slide.get("proof_refs", [])
        if not semantic_refs:
            diagnostics.append(make_diagnostic(
                code="PROOF_UNGROUNDED",
                severity="error",
                owner="proof",
                message="Visual asset expression requires a semantic proof reference.",
                artifact={"deck_id": deck["deck_id"], "slide_id": sid},
                details={"expression_id": expression_id},
                repair={"strategy": "repair_proof", "target_owner": "proof", "notes": "Attach a source-grounded proof before resolving visual assets."},
            ))
            continue

        closure = _proof_closure(semantic_refs, proofs_by_id)
        source_ids = []
        for proof in closure:
            source_ids.extend(proof.get("source_refs", []))
        source_ids = list(dict.fromkeys(source_ids))
        resolved_sources = [sources_by_id[source_id] for source_id in source_ids if source_id in sources_by_id]
        asset_source = _pick_image_source(expression_id, resolved_sources)
        if not asset_source:
            diagnostics.append(make_diagnostic(
                code="SOURCE_FIDELITY_CONFLICT",
                severity="error",
                owner="proof",
                message="Selected visual asset expression has no compatible image source in its proof lineage.",
                artifact={"deck_id": deck["deck_id"], "slide_id": sid},
                details={"expression_id": expression_id, "available_source_types": sorted({s.get('type') for s in resolved_sources})},
                repair={"strategy": "repair_source", "target_owner": "proof", "notes": "Provide an authoritative image/capture/render source; do not generate a factual replacement."},
            ))
            continue

        asset_proof = _find_asset_proof(asset_source["id"], closure)
        if not asset_proof:
            diagnostics.append(make_diagnostic(
                code="INVALID_REFERENCE",
                severity="error",
                owner="proof",
                message="Resolved image source is not directly owned by a proof in the slide proof lineage.",
                artifact={"deck_id": deck["deck_id"], "slide_id": sid},
                details={"source_ref": asset_source["id"]},
                repair={"strategy": "repair_proof", "target_owner": "proof", "notes": "Link the asset source directly from the proof that defines its fidelity rules."},
            ))
            continue

        fidelity = asset_proof.get("fidelity", {})
        allowed = list(dict.fromkeys(fidelity.get("allowed_transform", [])))
        forbidden = list(dict.fromkeys(fidelity.get("forbidden_transform", [])))
        region_contract = regions_by_slide.get(sid, {})
        available_regions = set(region_contract.get("regions", {}))
        if "primary" not in available_regions:
            diagnostics.append(make_diagnostic(
                code="NO_LAYOUT_FIT",
                severity="error",
                owner="layout",
                message="Asset expression requires a primary slide region.",
                artifact={"deck_id": deck["deck_id"], "slide_id": sid},
                details={"available_regions": sorted(available_regions)},
                repair={"strategy": "fallback_variant", "target_owner": "layout", "notes": "Choose a layout with a primary visual region."},
            ))
            continue

        region_bindings = {"primary": {"content": "asset", "required": True}}
        annotations_allowed = any(token in allowed for token in ("annotation", "highlight"))
        if expression_id == "source-figure" and "secondary" in available_regions:
            region_bindings["secondary"] = {"content": "annotations", "required": False}
        elif expression_id == "demo-screenshot" and "secondary" in available_regions:
            region_bindings["secondary"] = {"content": "demo_context", "required": False}
        elif expression_id == "product-hero" and "secondary" in available_regions:
            region_bindings["secondary"] = {"content": "supporting_copy", "required": False}

        rights = asset_source.get("rights", {})
        contract = {
            "schema_version": "0.1.0",
            "slide_id": sid,
            "expression_id": expression_id,
            "asset_kind": _asset_kind(expression_id),
            "semantic_proof_ref": semantic_refs[0],
            "asset_proof_ref": asset_proof["id"],
            "region_bindings": region_bindings,
            "asset_binding": {
                "source_ref": asset_source["id"],
                "source_type": "image",
                "origin": asset_source.get("origin", {}),
                **({"locator": asset_source["locator"]} if asset_source.get("locator") else {}),
                "trust_level": asset_source.get("trust", {}).get("level", "low"),
                "verified": bool(asset_source.get("trust", {}).get("verified")),
                "attribution_required": bool(rights.get("attribution_required", False)),
                **({"usage": rights["usage"]} if rights.get("usage") else {}),
                "status": "registry_only",
            },
            "fit": _fit_policy(expression_id, region_contract, allowed),
            "transforms": {"allowed": allowed, "forbidden": forbidden},
            "annotations": {
                "allowed": annotations_allowed,
                **({"target_region": "secondary"} if annotations_allowed and "secondary" in available_regions else {}),
                "preserve_source_labels": True,
            },
            "generated_replacement": {
                "allowed": False,
                "reason": "This expression is bound to a source-grounded factual or branded visual asset.",
            },
            "fidelity": {
                "source_grounded": True,
                "preserve_asset_content": True,
                "preserve_values": fidelity.get("preserve_values", "not_applicable"),
            },
        }

        for err in validator.iter_errors(contract):
            where = ".".join(str(x) for x in err.absolute_path) or "<root>"
            diagnostics.append(make_diagnostic(
                code="SOURCE_FIDELITY_CONFLICT",
                severity="error",
                owner="visual",
                message="Compiled asset contract failed schema validation.",
                artifact={"deck_id": deck["deck_id"], "slide_id": sid, "proof_id": asset_proof["id"]},
                details={"schema_path": where, "schema_error": err.message},
                repair={"strategy": "repair_source", "target_owner": "proof", "notes": "Repair asset source/fidelity semantics or asset compiler mapping."},
            ))
        contracts.append(contract)

    return contracts, diagnostics


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("fixture", nargs="?", default="fixtures/product-launch")
    args = ap.parse_args()
    fixture = Path(args.fixture)
    if not fixture.is_absolute():
        fixture = ROOT / fixture
    contracts, diagnostics = compile_fixture(fixture)
    if diagnostics:
        print("FAIL asset compile")
        for diagnostic in diagnostics:
            print(json.dumps(diagnostic, ensure_ascii=False))
        return 1
    print(json.dumps(contracts, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
