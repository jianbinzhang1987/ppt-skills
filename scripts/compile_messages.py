#!/usr/bin/env python3
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path

from jsonschema import Draft202012Validator

from compile_region_layouts import compile_fixture as compile_regions, gather_sources
from diagnostics import make_diagnostic
from select_expressions import ROOT, load, select_fixture


SUPPORTED = {
    "stage-statement",
    "executive-summary",
    "executive-answer",
    "recommendation-summary",
    "decision-ask",
}


def _message_kind(expression_id: str, claim_text: str) -> str:
    if expression_id == "stage-statement":
        return "question" if claim_text.rstrip().endswith(("?", "？")) else "statement"
    return {
        "executive-summary": "executive_summary",
        "executive-answer": "executive_answer",
        "recommendation-summary": "recommendation",
        "decision-ask": "decision",
    }[expression_id]


def _evidence_sources(proof_refs, proofs_by_id):
    sources = set()
    for proof_ref in proof_refs:
        sources |= gather_sources(proof_ref, proofs_by_id)
    return sorted(sources)


def _stage_intent(slide):
    stage = slide.get("context", {}).get("stage", {})
    result = {
        "reveal": stage.get("reveal", "none"),
        "motion_intent": stage.get("motion_intent", "none"),
    }
    for key in ("presenter_cue_before", "presenter_cue_after"):
        if stage.get(key):
            result[key] = stage[key]
    return result


def _structured_decision(deck, actions_by_id):
    decision = deck.get("decision", {})
    asks = decision.get("asks", [])
    if not asks or not all(isinstance(ask, dict) for ask in asks):
        return None
    result = {
        "question": decision["question"],
        "asks": [copy.deepcopy(ask) for ask in asks],
    }
    if decision.get("recommendation"):
        result["recommendation"] = decision["recommendation"]
    if decision.get("investment"):
        result["investment"] = copy.deepcopy(decision["investment"])
    for ask in result["asks"]:
        action_ref = ask.get("action_ref")
        if action_ref and action_ref not in actions_by_id:
            return None
    return result


def _action_summaries(action_refs, actions_by_id):
    result = []
    for action_ref in action_refs:
        action = actions_by_id[action_ref]
        item = {
            "id": action["id"],
            "text": action["text"],
            "owners": action["owners"],
            "status": action["status"],
        }
        for key in ("priority", "due"):
            if action.get(key):
                item[key] = action[key]
        result.append(item)
    return result


def compile_fixture(fixture: Path):
    selections = {x["slide_id"]: x for x in select_fixture(fixture)}
    slides = {x["id"]: x for x in load(fixture / "slides.json")}
    proofs_by_id = {x["id"]: x for x in load(fixture / "proofs.json")}
    actions_path = fixture / "actions.json"
    actions_by_id = {x["id"]: x for x in load(actions_path)} if actions_path.exists() else {}
    deck = load(fixture / "deck-brief.json")
    region_contracts, region_diagnostics = compile_regions(fixture)
    regions_by_slide = {x["slide_id"]: x for x in region_contracts}
    validator = Draft202012Validator(load(ROOT / "schemas" / "message-contract.schema.json"))

    contracts = []
    diagnostics = list(region_diagnostics)
    for sid, selection in selections.items():
        if "diagnostic" in selection or selection["expression_id"] not in SUPPORTED:
            continue
        slide = slides[sid]
        claim = slide.get("claim")
        if not claim:
            diagnostics.append(make_diagnostic(
                code="PROOF_UNGROUNDED",
                severity="error",
                owner="narrative",
                message="Message expression requires an explicit slide claim.",
                artifact={"deck_id": deck["deck_id"], "slide_id": sid},
                details={"expression_id": selection["expression_id"]},
                repair={"strategy": "rewrite", "target_owner": "narrative", "notes": "Write the slide claim explicitly; do not let the renderer invent it."},
            ))
            continue

        region_contract = regions_by_slide.get(sid, {})
        available_regions = set(region_contract.get("regions", {}))
        proof_refs = slide.get("proof_refs", [])
        action_refs = slide.get("action_refs", [])
        missing_actions = [ref for ref in action_refs if ref not in actions_by_id]
        if missing_actions:
            diagnostics.append(make_diagnostic(
                code="INVALID_REFERENCE",
                severity="error",
                owner="proof",
                message="Message slide references unknown actions.",
                artifact={"deck_id": deck["deck_id"], "slide_id": sid},
                details={"missing_action_refs": missing_actions},
                repair={"strategy": "repair_proof", "target_owner": "proof", "notes": "Repair action references before message compilation."},
            ))
            continue

        expression_id = selection["expression_id"]
        content = {
            "claim": {"id": claim["id"], "text": claim["text"]},
        }
        if slide.get("purpose"):
            content["purpose"] = copy.deepcopy(slide["purpose"])
        if proof_refs:
            content["evidence_refs"] = list(proof_refs)
            sources = _evidence_sources(proof_refs, proofs_by_id)
            if sources:
                content["source_refs"] = sources
        if action_refs:
            content["actions"] = _action_summaries(action_refs, actions_by_id)

        content_status = "resolved"
        if expression_id == "decision-ask":
            decision = _structured_decision(deck, actions_by_id)
            if not decision:
                content_status = "semantic_only"
            else:
                content["decision"] = decision
        elif expression_id == "executive-summary":
            # A synthesis proof is not display-ready summary copy. Without explicit purpose/support text,
            # keep the core claim resolved but require an upstream content resolver for the body.
            if not slide.get("purpose"):
                content_status = "semantic_only"

        region_bindings = {}
        if expression_id == "stage-statement":
            target = "primary" if "primary" in available_regions else ("headline" if "headline" in available_regions else None)
            if target:
                region_bindings[target] = {"content": "claim", "required": True}
            if "secondary" in available_regions and slide.get("purpose"):
                region_bindings["secondary"] = {"content": "purpose", "required": False}
        else:
            if "headline" in available_regions:
                region_bindings["headline"] = {"content": "claim", "required": True}
            elif "primary" in available_regions:
                region_bindings["primary"] = {"content": "claim", "required": True}
            if expression_id == "decision-ask" and "primary" in available_regions:
                region_bindings["primary"] = {"content": "decision", "required": content_status == "resolved"}
            elif "primary" in available_regions and slide.get("purpose"):
                region_bindings["primary"] = {"content": "purpose", "required": False}
            if "secondary" in available_regions:
                if action_refs:
                    region_bindings["secondary"] = {"content": "actions", "required": False}
                elif proof_refs:
                    region_bindings["secondary"] = {"content": "evidence_refs", "required": False}

        if not region_bindings:
            diagnostics.append(make_diagnostic(
                code="NO_LAYOUT_FIT",
                severity="error",
                owner="layout",
                message="Message compiler could not bind resolved message content to any slide region.",
                artifact={"deck_id": deck["deck_id"], "slide_id": sid},
                details={"available_regions": sorted(available_regions)},
                repair={"strategy": "fallback_variant", "target_owner": "layout", "notes": "Choose a region layout that can host message content."},
            ))
            continue

        contract = {
            "schema_version": "0.1.0",
            "slide_id": sid,
            "expression_id": expression_id,
            "message_kind": _message_kind(expression_id, claim["text"]),
            "content_status": content_status,
            "region_bindings": region_bindings,
            "content": content,
            "delivery": {
                "mode": deck["delivery"]["mode"],
                "stage_intent": _stage_intent(slide),
            },
            "fidelity": {
                "preserve_claim_text": True,
                "allow_generated_support_copy": False,
                "evidence_refs_are_display_copy": False,
            },
        }

        for err in validator.iter_errors(contract):
            where = ".".join(str(x) for x in err.absolute_path) or "<root>"
            diagnostics.append(make_diagnostic(
                code="CONTENT_OVER_BUDGET",
                severity="error",
                owner="narrative",
                message="Compiled message contract failed schema validation.",
                artifact={"deck_id": deck["deck_id"], "slide_id": sid},
                details={"schema_path": where, "schema_error": err.message},
                repair={"strategy": "rewrite", "target_owner": "narrative", "notes": "Repair explicit message/decision content; do not synthesize supporting copy in the renderer."},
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
        print("FAIL message compile")
        for diagnostic in diagnostics:
            print(json.dumps(diagnostic, ensure_ascii=False))
        return 1
    print(json.dumps(contracts, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
