#!/usr/bin/env python3
"""Validate a presentation fixture against JSON Schemas and cross-file invariants."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from jsonschema import Draft202012Validator

from project_design import resolve_project_design


ROOT = Path(__file__).resolve().parents[1]
SCHEMAS = ROOT / "schemas"
ONTOLOGY = ROOT / "ontology"


def load_json(path: Path):
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def schema(name: str):
    return load_json(SCHEMAS / name)


def validate_schema(instance, schema_doc, label: str, errors: list[str]) -> None:
    validator = Draft202012Validator(schema_doc)
    for error in sorted(validator.iter_errors(instance), key=lambda e: list(e.absolute_path)):
        location = ".".join(str(p) for p in error.absolute_path) or "<root>"
        errors.append(f"SCHEMA {label}:{location}: {error.message}")


def unique_index(items: list[dict], key: str, label: str, errors: list[str]) -> dict[str, dict]:
    result: dict[str, dict] = {}
    for item in items:
        value = item.get(key)
        if value in result:
            errors.append(f"REF {label}: duplicate {key}={value!r}")
        else:
            result[value] = item
    return result


def positive_overlap(a: dict, b: dict) -> bool:
    return (
        a["x"] < b["x"] + b["w"]
        and a["x"] + a["w"] > b["x"]
        and a["y"] < b["y"] + b["h"]
        and a["y"] + a["h"] > b["y"]
    )


def max_run(values: list[str], target: str) -> int:
    best = current = 0
    for value in values:
        if value == target:
            current += 1
            best = max(best, current)
        else:
            current = 0
    return best


def max_same_run(values: list[str]) -> int:
    if not values:
        return 0
    best = current = 1
    previous = values[0]
    for value in values[1:]:
        if value == previous:
            current += 1
            best = max(best, current)
        else:
            current = 1
            previous = value
    return best


def detect_proof_cycles(proofs_by_id: dict[str, dict], errors: list[str]) -> None:
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(proof_id: str, path: list[str]) -> None:
        if proof_id in visited:
            return
        if proof_id in visiting:
            cycle = " -> ".join(path + [proof_id])
            errors.append(f"REF proofs: cycle detected: {cycle}")
            return
        visiting.add(proof_id)
        proof = proofs_by_id.get(proof_id, {})
        for ref in proof.get("evidence_refs", []):
            if ref in proofs_by_id:
                visit(ref, path + [proof_id])
        visiting.remove(proof_id)
        visited.add(proof_id)

    for proof_id in proofs_by_id:
        visit(proof_id, [])


def validate_fixture(fixture: Path) -> tuple[list[str], dict]:
    errors: list[str] = []

    deck = load_json(fixture / "deck-brief.json")
    design = resolve_project_design(fixture)
    if design["status"] != "resolved":
        return ["DESIGN " + error for error in design["errors"]], {"slides": 0, "proofs": 0, "sources": 0}
    brand = design["brand"]
    lock = design["deck_lock"]
    sources = load_json(fixture / "sources.json")
    proofs = load_json(fixture / "proofs.json")
    actions_path = fixture / "actions.json"
    actions = load_json(actions_path) if actions_path.exists() else []
    slides = load_json(fixture / "slides.json")
    layouts = load_json(fixture / "layout-contracts.json")
    compatibility = load_json(ONTOLOGY / "compatibility-rules.json")

    validate_schema(deck, schema("deck-brief.schema.json"), "deck-brief", errors)
    validate_schema(brand, schema("brand-pack.schema.json"), "brand-pack", errors)
    validate_schema(lock, schema("deck-lock.schema.json"), "deck-lock", errors)

    source_schema = schema("source.schema.json")
    proof_schema = schema("proof.schema.json")
    action_schema = schema("action.schema.json")
    slide_schema = schema("slide-ir.schema.json")
    layout_schema = schema("layout-contract.schema.json")

    for i, item in enumerate(sources):
        validate_schema(item, source_schema, f"sources[{i}]", errors)
    for i, item in enumerate(proofs):
        validate_schema(item, proof_schema, f"proofs[{i}]", errors)
    for i, item in enumerate(actions):
        validate_schema(item, action_schema, f"actions[{i}]", errors)
    for i, item in enumerate(slides):
        validate_schema(item, slide_schema, f"slides[{i}]", errors)
    for i, item in enumerate(layouts):
        validate_schema(item, layout_schema, f"layout-contracts[{i}]", errors)

    sources_by_id = unique_index(sources, "id", "sources", errors)
    proofs_by_id = unique_index(proofs, "id", "proofs", errors)
    actions_by_id = unique_index(actions, "id", "actions", errors)
    slides_by_id = unique_index(slides, "id", "slides", errors)
    layouts_by_slide = unique_index(layouts, "slide_id", "layouts", errors)

    claim_ids: set[str] = set()
    for slide in slides:
        claim = slide.get("claim")
        if claim:
            claim_id = claim["id"]
            if claim_id in claim_ids:
                errors.append(f"REF slides: duplicate claim id={claim_id!r}")
            claim_ids.add(claim_id)

    expected_orders = list(range(1, len(slides) + 1))
    actual_orders = sorted(slide["order"] for slide in slides)
    if actual_orders != expected_orders:
        errors.append(f"REF slides: orders must be contiguous 1..N, got {actual_orders}")

    target_slides = deck["constraints"]["target_slides"]
    if len(slides) != target_slides:
        errors.append(f"REF deck: target_slides={target_slides}, actual={len(slides)}")

    if deck.get("decision", {}).get("required") and not any(s["role"] == "decide" for s in slides):
        errors.append("REF deck: decision.required=true but no slide has role=decide")

    decision_asks = deck.get("decision", {}).get("asks", [])
    structured_ask_ids = []
    for ask in decision_asks:
        if isinstance(ask, dict):
            structured_ask_ids.append(ask["id"])
            action_ref = ask.get("action_ref")
            if action_ref and action_ref not in actions_by_id:
                errors.append(f"REF deck: decision ask={ask['id']} references unknown action_ref={action_ref}")
    if len(structured_ask_ids) != len(set(structured_ask_ids)):
        errors.append("REF deck: duplicate structured decision ask ids")

    delivery_mode = deck["delivery"]["mode"]
    if delivery_mode == "live_stage":
        staged = [s for s in slides if s.get("context", {}).get("stage")]
        if not staged:
            errors.append("DELIVERY live_stage: at least one slide must declare stage intent")
        elif not any(
            s["context"]["stage"].get("motion_intent", "none") != "none"
            or s["context"]["stage"].get("reveal", "none") != "none"
            for s in staged
        ):
            errors.append("DELIVERY live_stage: stage metadata exists but no reveal or motion intent is active")

    if deck.get("brand", {}).get("pack_ref") != brand["id"]:
        errors.append("REF brand: deck.brand.pack_ref does not match brand-pack.id")
    if lock["brand_pack_ref"] != brand["id"]:
        errors.append("REF brand: deck-lock.brand_pack_ref does not match brand-pack.id")
    if lock["deck_id"] != deck["deck_id"]:
        errors.append("REF deck: deck-lock.deck_id does not match deck-brief.deck_id")
    if lock["design_language"]["family"] != brand["family"]:
        errors.append("REF brand: deck-lock design family does not match brand-pack family")

    for proof in proofs:
        proof_id = proof["id"]
        for source_ref in proof.get("source_refs", []):
            if source_ref not in sources_by_id:
                errors.append(f"REF {proof_id}: unknown source_ref={source_ref}")

        stats = proof.get("statistics", {})
        interval = stats.get("confidence_interval")
        if interval and interval["lower"] > interval["upper"]:
            errors.append(f"REF {proof_id}: confidence interval lower exceeds upper")

        temporal_items = proof.get("temporal_items", [])
        temporal_ids = [item.get("id") for item in temporal_items]
        if len(temporal_ids) != len(set(temporal_ids)):
            errors.append(f"REF {proof_id}: duplicate temporal item ids")
        temporal_orders = [item.get("order") for item in temporal_items if item.get("order") is not None]
        if len(temporal_orders) != len(set(temporal_orders)):
            errors.append(f"REF {proof_id}: duplicate temporal item order values")

        framework_items = proof.get("framework_items", [])
        framework_ids = [item["id"] for item in framework_items]
        if len(framework_ids) != len(set(framework_ids)):
            errors.append(f"REF {proof_id}: duplicate framework item ids")
        framework_priorities = [item.get("priority") for item in framework_items if item.get("priority") is not None]
        if len(framework_priorities) != len(set(framework_priorities)):
            errors.append(f"REF {proof_id}: duplicate framework item priorities")

        comparison = proof.get("comparison_model")
        if comparison:
            dimension_ids = [dimension["id"] for dimension in comparison["dimensions"]]
            if len(dimension_ids) != len(set(dimension_ids)):
                errors.append(f"REF {proof_id}: duplicate comparison dimension ids")
            item_ids = [item["id"] for item in comparison["items"]]
            if len(item_ids) != len(set(item_ids)):
                errors.append(f"REF {proof_id}: duplicate comparison item ids")
            dimension_set = set(dimension_ids)
            for item in comparison["items"]:
                value_keys = set(item["values"])
                if value_keys != dimension_set:
                    errors.append(
                        f"REF {proof_id}: comparison item={item['id']} values must match dimensions exactly"
                    )
            weights = [dimension.get("weight") for dimension in comparison["dimensions"]]
            if all(weight is not None for weight in weights) and abs(sum(weights) - 1.0) > 1e-6:
                errors.append(f"REF {proof_id}: comparison dimension weights must sum to 1.0")

        risk_model = proof.get("risk_model")
        if risk_model:
            risk_ids = [item["id"] for item in risk_model["items"]]
            if len(risk_ids) != len(set(risk_ids)):
                errors.append(f"REF {proof_id}: duplicate risk item ids")
            p_max = risk_model["axes"]["probability"]["scale_max"]
            i_max = risk_model["axes"]["impact"]["scale_max"]
            for item in risk_model["items"]:
                if item["probability"] > p_max or item["impact"] > i_max:
                    errors.append(f"REF {proof_id}: risk item={item['id']} exceeds axis scale")

        entities = proof.get("entities", [])
        entity_ids = [entity.get("id") for entity in entities]
        if len(entity_ids) != len(set(entity_ids)):
            errors.append(f"REF {proof_id}: duplicate entity ids")
        entity_id_set = set(entity_ids)
        relationships = proof.get("relationships", [])
        if relationships and not entities:
            errors.append(f"REF {proof_id}: relationships require declared entities")
        for relationship in relationships:
            if relationship.get("from") not in entity_id_set:
                errors.append(
                    f"REF {proof_id}: relationship.from={relationship.get('from')} is not a declared entity"
                )
            if relationship.get("to") not in entity_id_set:
                errors.append(
                    f"REF {proof_id}: relationship.to={relationship.get('to')} is not a declared entity"
                )

        for evidence_ref in proof.get("evidence_refs", []):
            if evidence_ref not in proofs_by_id:
                errors.append(f"REF {proof_id}: unknown evidence_ref={evidence_ref}")
            if evidence_ref == proof_id:
                errors.append(f"REF {proof_id}: proof cannot reference itself")
        for claim_ref in proof.get("supports_claims", []):
            if claim_ref not in claim_ids:
                errors.append(f"REF {proof_id}: unknown supports_claim={claim_ref}")

    detect_proof_cycles(proofs_by_id, errors)

    for action in actions:
        action_id = action["id"]
        for proof_ref in action.get("proof_refs", []):
            if proof_ref not in proofs_by_id:
                errors.append(f"REF {action_id}: unknown proof_ref={proof_ref}")
        for source_ref in action.get("source_refs", []):
            if source_ref not in sources_by_id:
                errors.append(f"REF {action_id}: unknown source_ref={source_ref}")

    for slide in slides:
        slide_id = slide["id"]
        for proof_ref in slide.get("proof_refs", []):
            if proof_ref not in proofs_by_id:
                errors.append(f"REF {slide_id}: unknown proof_ref={proof_ref}")
        for action_ref in slide.get("action_refs", []):
            if action_ref not in actions_by_id:
                errors.append(f"REF {slide_id}: unknown action_ref={action_ref}")
        continuity = slide.get("continuity", {})
        for key in ("from_slide", "to_slide"):
            ref = continuity.get(key)
            if ref and ref not in slides_by_id:
                errors.append(f"REF {slide_id}: unknown continuity.{key}={ref}")
            if ref == slide_id:
                errors.append(f"REF {slide_id}: continuity.{key} cannot reference itself")

        to_slide = continuity.get("to_slide")
        if to_slide in slides_by_id:
            reciprocal_from = slides_by_id[to_slide].get("continuity", {}).get("from_slide")
            if reciprocal_from and reciprocal_from != slide_id:
                errors.append(
                    f"REF {slide_id}: continuity.to_slide={to_slide} conflicts with "
                    f"{to_slide}.continuity.from_slide={reciprocal_from}"
                )

        from_slide = continuity.get("from_slide")
        if from_slide in slides_by_id:
            reciprocal_to = slides_by_id[from_slide].get("continuity", {}).get("to_slide")
            if reciprocal_to and reciprocal_to != slide_id:
                errors.append(
                    f"REF {slide_id}: continuity.from_slide={from_slide} conflicts with "
                    f"{from_slide}.continuity.to_slide={reciprocal_to}"
                )

    if set(layouts_by_slide) != set(slides_by_id):
        missing = sorted(set(slides_by_id) - set(layouts_by_slide))
        extra = sorted(set(layouts_by_slide) - set(slides_by_id))
        if missing:
            errors.append(f"REF layouts: missing contracts for {missing}")
        if extra:
            errors.append(f"REF layouts: contracts for unknown slides {extra}")

    sorted_slides = sorted(slides, key=lambda s: s["order"])
    lock_beats = lock["rhythm"].get("beats", [])
    if lock_beats and len(lock_beats) != len(sorted_slides):
        errors.append("REF rhythm: deck-lock beats length must match slide count")

    ordered_beats: list[str] = []
    ordered_families: list[str] = []
    for i, slide in enumerate(sorted_slides):
        slide_id = slide["id"]
        contract = layouts_by_slide.get(slide_id)
        if not contract:
            continue

        slots = contract["slots"]
        slot_names = set(slots)
        for name in contract["reading_order"]:
            if name not in slot_names:
                errors.append(f"LAYOUT {slide_id}: reading_order references missing slot={name}")
        if contract["anchor"] not in slot_names:
            errors.append(f"LAYOUT {slide_id}: anchor references missing slot={contract['anchor']}")

        slide_proofs = set(slide.get("proof_refs", []))
        for proof_ref in contract["expression"].get("proof_refs", []):
            if proof_ref not in proofs_by_id:
                errors.append(f"LAYOUT {slide_id}: expression references unknown proof={proof_ref}")
            if proof_ref not in slide_proofs:
                errors.append(f"LAYOUT {slide_id}: expression proof={proof_ref} is not attached to slide")

        for slot_name, slot in slots.items():
            if slot["x"] + slot["w"] > 1 + 1e-9 or slot["y"] + slot["h"] > 1 + 1e-9:
                errors.append(f"LAYOUT {slide_id}:{slot_name}: slot exceeds normalized canvas")
            proof_ref = slot.get("proof_ref")
            if proof_ref:
                if proof_ref not in proofs_by_id:
                    errors.append(f"LAYOUT {slide_id}:{slot_name}: unknown proof_ref={proof_ref}")
                if proof_ref not in slide_proofs:
                    errors.append(f"LAYOUT {slide_id}:{slot_name}: proof_ref={proof_ref} is not attached to slide")

        if contract["constraints"].get("collision_allowed") is False:
            names = list(slots)
            for a_i in range(len(names)):
                for b_i in range(a_i + 1, len(names)):
                    a_name, b_name = names[a_i], names[b_i]
                    if positive_overlap(slots[a_name], slots[b_name]):
                        errors.append(f"LAYOUT {slide_id}: slots overlap: {a_name} <-> {b_name}")

        role = slide["role"]
        density = contract["layout"]["density"]
        role_rule = compatibility["role_rules"].get(role)
        if role_rule and density not in role_rule["allowed_density"]:
            errors.append(
                f"ONTOLOGY {slide_id}: role={role} does not allow density={density}"
            )

        expression_family = contract["expression"]["family"]
        expression_proofs = contract["expression"].get("proof_refs", [])
        if expression_proofs:
            primary_proof = proofs_by_id.get(expression_proofs[0])
            if primary_proof:
                proof_family = primary_proof["family"]
                proof_rule = compatibility["proof_family_rules"].get(proof_family)
                if proof_rule and expression_family not in proof_rule["allowed_expression_families"]:
                    errors.append(
                        f"ONTOLOGY {slide_id}: proof family={proof_family} does not allow "
                        f"expression family={expression_family}"
                    )
                if expression_family in {"diagram", "flow", "hierarchy", "network"}:
                    if not primary_proof.get("entities") or not primary_proof.get("relationships"):
                        errors.append(
                            f"GRAPH {slide_id}: expression family={expression_family} requires "
                            f"structured entities and relationships on proof={primary_proof['id']}"
                        )

        beat = contract["layout"]["rhythm_beat"]
        ordered_beats.append(beat)
        ordered_families.append(contract["layout"]["family"])
        if lock_beats and i < len(lock_beats) and beat != lock_beats[i]:
            errors.append(f"REF rhythm {slide_id}: layout beat={beat}, deck-lock beat={lock_beats[i]}")

    max_dense = lock["rhythm"]["max_consecutive_dense"]
    if max_run(ordered_beats, "dense") > max_dense:
        errors.append(f"DECK rhythm: consecutive dense pages exceed max={max_dense}")

    max_same = lock["repetition"]["max_same_composition_consecutive"]
    if max_same_run(ordered_families) > max_same:
        errors.append(f"DECK repetition: consecutive identical composition exceeds max={max_same}")

    if delivery_mode == "live_stage" and not any(beat in {"pivot", "climax", "breathe"} for beat in ordered_beats):
        errors.append("DELIVERY live_stage: rhythm must include at least one pivot, climax, or breathe beat")

    delivery_rule = compatibility["delivery_rules"].get(delivery_mode)
    if delivery_rule and ordered_beats:
        dense_ratio = ordered_beats.count("dense") / len(ordered_beats)
        if dense_ratio > delivery_rule["max_dense_ratio"] + 1e-9:
            errors.append(
                f"ONTOLOGY delivery={delivery_mode}: dense ratio={dense_ratio:.2f} exceeds "
                f"max={delivery_rule['max_dense_ratio']:.2f}"
            )

    if lock["repetition"].get("controlled_diversity") and len(set(ordered_families)) < 4:
        errors.append("DECK repetition: controlled_diversity requires at least 4 composition families in this fixture")

    stats = {
        "slides": len(slides),
        "sources": len(sources),
        "proofs": len(proofs),
        "actions": len(actions),
        "proof_modes": dict(Counter(p["mode"] for p in proofs)),
        "roles": dict(Counter(s["role"] for s in slides)),
        "composition_families": dict(Counter(ordered_families)),
        "rhythm_beats": dict(Counter(ordered_beats)),
    }
    return errors, stats


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("fixture", nargs="?", default="fixtures/ceo-strategy")
    args = parser.parse_args()

    fixture = Path(args.fixture)
    if not fixture.is_absolute():
        fixture = ROOT / fixture

    errors, stats = validate_fixture(fixture)
    if errors:
        print(f"FAIL {fixture}")
        for error in errors:
            print(f"- {error}")
        return 1

    print(f"PASS {fixture}")
    for key, value in stats.items():
        print(f"- {key}: {value}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
