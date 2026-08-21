#!/usr/bin/env python3
from __future__ import annotations

from compile_messages import SUPPORTED, compile_fixture as compile_messages
from compile_region_layouts import compile_fixture as compile_regions, gather_sources
from select_expressions import ROOT, load, select_fixture


def validate_all():
    errors = []
    fixture_dirs = sorted(
        p for p in (ROOT / "fixtures").iterdir()
        if p.is_dir() and (p / "deck-brief.json").exists()
    )
    total = 0
    resolved = 0
    semantic_only = 0
    kinds = set()

    for fixture in fixture_dirs:
        selections = {x["slide_id"]: x for x in select_fixture(fixture)}
        expected = {
            sid for sid, selection in selections.items()
            if "diagnostic" not in selection and selection["expression_id"] in SUPPORTED
        }
        contracts, diagnostics = compile_messages(fixture)
        if diagnostics:
            for diagnostic in diagnostics:
                errors.append(f"{fixture.name}: {diagnostic['code']}: {diagnostic['message']}")
            continue
        by_slide = {c["slide_id"]: c for c in contracts}
        if set(by_slide) != expected:
            errors.append(
                f"{fixture.name}: message contract slide set mismatch "
                f"expected={sorted(expected)} actual={sorted(by_slide)}"
            )

        region_contracts, region_diagnostics = compile_regions(fixture)
        if region_diagnostics:
            errors.append(f"{fixture.name}: region compiler diagnostics prevent message validation")
            continue
        regions_by_slide = {c["slide_id"]: c for c in region_contracts}
        slides = {s["id"]: s for s in load(fixture / "slides.json")}
        proofs = {p["id"]: p for p in load(fixture / "proofs.json")}
        actions_path = fixture / "actions.json"
        actions = {a["id"]: a for a in load(actions_path)} if actions_path.exists() else {}
        deck = load(fixture / "deck-brief.json")

        for sid, contract in by_slide.items():
            total += 1
            kinds.add(contract["message_kind"])
            if contract["content_status"] == "resolved":
                resolved += 1
            else:
                semantic_only += 1

            slide = slides[sid]
            selection = selections[sid]
            available_regions = set(regions_by_slide[sid]["regions"])
            if not set(contract["region_bindings"]).issubset(available_regions):
                errors.append(f"{fixture.name}/{sid}: message contract binds unavailable regions")

            claim = slide.get("claim")
            if not claim:
                errors.append(f"{fixture.name}/{sid}: message contract exists without source claim")
                continue
            compiled_claim = contract["content"]["claim"]
            if compiled_claim != {"id": claim["id"], "text": claim["text"]}:
                errors.append(f"{fixture.name}/{sid}: claim text/id changed during message compilation")

            if slide.get("purpose"):
                if contract["content"].get("purpose") != slide["purpose"]:
                    errors.append(f"{fixture.name}/{sid}: purpose changed during message compilation")
            elif contract["content"].get("purpose"):
                errors.append(f"{fixture.name}/{sid}: compiler invented slide purpose")

            proof_refs = slide.get("proof_refs", [])
            if proof_refs:
                if contract["content"].get("evidence_refs") != proof_refs:
                    errors.append(f"{fixture.name}/{sid}: evidence refs changed during message compilation")
                expected_sources = set()
                for proof_ref in proof_refs:
                    expected_sources |= gather_sources(proof_ref, proofs)
                if contract["content"].get("source_refs", []) != sorted(expected_sources):
                    errors.append(f"{fixture.name}/{sid}: message source lineage changed")
            elif contract["content"].get("evidence_refs"):
                errors.append(f"{fixture.name}/{sid}: compiler invented evidence references")

            action_refs = slide.get("action_refs", [])
            compiled_actions = contract["content"].get("actions", [])
            if action_refs:
                if [a["id"] for a in compiled_actions] != action_refs:
                    errors.append(f"{fixture.name}/{sid}: action order/IDs changed")
                for compiled, action_ref in zip(compiled_actions, action_refs):
                    action = actions[action_ref]
                    if compiled["text"] != action["text"] or compiled["owners"] != action["owners"] or compiled["status"] != action["status"]:
                        errors.append(f"{fixture.name}/{sid}: action display semantics changed for {action_ref}")
                    for key in ("priority", "due"):
                        if action.get(key) is not None and compiled.get(key) != action[key]:
                            errors.append(f"{fixture.name}/{sid}: action field={key} changed for {action_ref}")
            elif compiled_actions:
                errors.append(f"{fixture.name}/{sid}: compiler invented action content")

            stage = slide.get("context", {}).get("stage", {})
            compiled_stage = contract["delivery"]["stage_intent"]
            if compiled_stage["reveal"] != stage.get("reveal", "none"):
                errors.append(f"{fixture.name}/{sid}: stage reveal intent changed")
            if compiled_stage["motion_intent"] != stage.get("motion_intent", "none"):
                errors.append(f"{fixture.name}/{sid}: stage motion intent changed")

            expression_id = selection["expression_id"]
            if expression_id == "stage-statement":
                expected_kind = "question" if claim["text"].rstrip().endswith(("?", "？")) else "statement"
                if contract["message_kind"] != expected_kind:
                    errors.append(f"{fixture.name}/{sid}: stage statement/question classification changed")
                if contract["content_status"] != "resolved":
                    errors.append(f"{fixture.name}/{sid}: explicit stage claim should be resolved")
            elif expression_id == "decision-ask":
                decision = deck.get("decision", {})
                asks = decision.get("asks", [])
                if not asks or not all(isinstance(ask, dict) for ask in asks):
                    if contract["content_status"] != "semantic_only":
                        errors.append(f"{fixture.name}/{sid}: unstructured decision asks must not be marked resolved")
                else:
                    if contract["content_status"] != "resolved":
                        errors.append(f"{fixture.name}/{sid}: structured decision asks should be resolved")
                    compiled_decision = contract["content"].get("decision")
                    if not compiled_decision:
                        errors.append(f"{fixture.name}/{sid}: resolved decision ask missing decision payload")
                    else:
                        if compiled_decision["question"] != decision["question"] or compiled_decision["asks"] != asks:
                            errors.append(f"{fixture.name}/{sid}: decision question/asks changed during compilation")
                        if decision.get("investment") and compiled_decision.get("investment") != decision["investment"]:
                            errors.append(f"{fixture.name}/{sid}: decision investment changed")
            elif expression_id == "executive-summary":
                expected_status = "resolved" if slide.get("purpose") else "semantic_only"
                if contract["content_status"] != expected_status:
                    errors.append(f"{fixture.name}/{sid}: executive-summary content status should be {expected_status}")
            else:
                if contract["content_status"] != "resolved":
                    errors.append(f"{fixture.name}/{sid}: explicit message content should be resolved")

            if not contract["fidelity"]["preserve_claim_text"]:
                errors.append(f"{fixture.name}/{sid}: claim preservation must be mandatory")
            if contract["fidelity"]["allow_generated_support_copy"]:
                errors.append(f"{fixture.name}/{sid}: generated supporting copy must remain forbidden")
            if contract["fidelity"]["evidence_refs_are_display_copy"]:
                errors.append(f"{fixture.name}/{sid}: evidence refs may not be treated as display copy")

    return errors, {
        "fixtures": len(fixture_dirs),
        "messages": total,
        "resolved": resolved,
        "semantic_only": semantic_only,
        "kinds": sorted(kinds),
    }


def main() -> int:
    errors, stats = validate_all()
    if errors:
        print("FAIL message compiler")
        for error in errors:
            print(f"- {error}")
        return 1
    print("PASS message compiler")
    print(
        f"- fixtures={stats['fixtures']} messages={stats['messages']} "
        f"resolved={stats['resolved']} semantic_only={stats['semantic_only']}"
    )
    print(f"- kinds={','.join(stats['kinds'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
