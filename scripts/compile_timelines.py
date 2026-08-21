#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from jsonschema import Draft202012Validator

from compile_region_layouts import gather_sources
from diagnostics import make_diagnostic
from select_expressions import ROOT, load, select_fixture


def _box(x, y, w, h):
    return {
        "x": round(max(0.0, min(1.0 - w, x)), 6),
        "y": round(max(0.0, min(1.0 - h, y)), 6),
        "w": round(w, 6),
        "h": round(h, 6),
    }


def _positions(count: int):
    if count <= 1:
        return [0.5]
    start, end = 0.10, 0.90
    step = (end - start) / (count - 1)
    return [start + i * step for i in range(count)]


def _timeline_kind(proof, has_actions):
    if has_actions:
        return "action_tracker"
    preferred = " ".join(proof.get("preferred_expressions", [])).lower()
    if "launch" in preferred or "availability" in preferred:
        return "launch_sequence"
    if "migration" in preferred:
        return "migration_roadmap"
    if "phase_gate" in preferred or "phase gates" in preferred:
        return "phase_gate_roadmap"
    return "milestone_roadmap"


def _items_from_temporal_proof(proof):
    raw = list(proof.get("temporal_items", []))
    raw.sort(key=lambda x: (x.get("order", 10**9), x["id"]))
    positions = _positions(len(raw))
    item_w = min(0.24, max(0.12, 0.72 / max(1, len(raw))))
    items = []
    for i, item in enumerate(raw):
        y = 0.08 if i % 2 == 0 else 0.66
        compiled = {
            "id": item["id"],
            "label": item["label"],
            "order": item.get("order", i + 1),
            "position": round(positions[i], 6),
            "box": _box(positions[i] - item_w / 2, y, item_w, 0.20),
            "gate": item.get("gate", False),
        }
        for key in ("date", "start", "end", "phase", "status"):
            if item.get(key) is not None:
                compiled[key] = item[key]
        if item.get("owner"):
            compiled["owners"] = [item["owner"]]
        items.append(compiled)
    return items


def _items_from_actions(action_refs, actions_by_id):
    actions = [actions_by_id[action_id] for action_id in action_refs]
    positions = _positions(len(actions))
    item_w = min(0.24, max(0.12, 0.72 / max(1, len(actions))))
    items = []
    for i, action in enumerate(actions):
        y = 0.08 if i % 2 == 0 else 0.66
        compiled = {
            "id": action["id"],
            "label": action["text"],
            "order": i + 1,
            "position": round(positions[i], 6),
            "box": _box(positions[i] - item_w / 2, y, item_w, 0.20),
            "gate": False,
            "status": action["status"],
            "owners": action["owners"],
        }
        if action.get("priority"):
            compiled["priority"] = action["priority"]
        if action.get("due"):
            compiled["due"] = action["due"]
        if action.get("phase"):
            compiled["phase"] = action["phase"]
        items.append(compiled)
    return items


def compile_fixture(fixture: Path):
    selections = {x["slide_id"]: x for x in select_fixture(fixture)}
    slides = {x["id"]: x for x in load(fixture / "slides.json")}
    proofs_by_id = {x["id"]: x for x in load(fixture / "proofs.json")}
    actions_path = fixture / "actions.json"
    actions_by_id = {x["id"]: x for x in load(actions_path)} if actions_path.exists() else {}
    deck = load(fixture / "deck-brief.json")
    validator = Draft202012Validator(load(ROOT / "schemas" / "timeline-contract.schema.json"))

    contracts = []
    diagnostics = []
    for sid, selection in selections.items():
        if "diagnostic" in selection or selection["expression_family"] != "timeline":
            continue
        if selection["expression_id"] != "milestone-timeline":
            diagnostics.append(make_diagnostic(
                code="PROOF_EXPRESSION_MISMATCH",
                severity="error",
                owner="visual",
                message="Selected timeline expression has no internal timeline compiler mapping.",
                artifact={"deck_id": deck["deck_id"], "slide_id": sid},
                details={"expression_id": selection["expression_id"]},
                repair={"strategy": "reselect_expression", "target_owner": "visual", "notes": "Choose milestone-timeline or add a timeline compiler mapping."},
            ))
            continue

        slide = slides[sid]
        action_refs = slide.get("action_refs", [])
        temporal_proofs = [
            proofs_by_id[r] for r in slide.get("proof_refs", [])
            if r in proofs_by_id and proofs_by_id[r].get("temporal_items")
        ]
        supporting_proof = proofs_by_id.get(slide.get("proof_refs", [None])[0]) if slide.get("proof_refs") else None

        if action_refs:
            missing = [r for r in action_refs if r not in actions_by_id]
            if missing:
                diagnostics.append(make_diagnostic(
                    code="INVALID_REFERENCE",
                    severity="error",
                    owner="proof",
                    message="Timeline action tracker references unknown actions.",
                    artifact={"deck_id": deck["deck_id"], "slide_id": sid},
                    details={"missing_action_refs": missing},
                    repair={"strategy": "repair_proof", "target_owner": "proof", "notes": "Repair Slide.action_refs before timeline compilation."},
                ))
                continue
            items = _items_from_actions(action_refs, actions_by_id)
            proof = supporting_proof
            source_refs = set()
            if proof:
                source_refs |= gather_sources(proof["id"], proofs_by_id)
            for action_id in action_refs:
                source_refs.update(actions_by_id[action_id].get("source_refs", []))
            mode = "action_refs"
            ordering = "source_order"
        elif temporal_proofs:
            proof = temporal_proofs[0]
            items = _items_from_temporal_proof(proof)
            source_refs = gather_sources(proof["id"], proofs_by_id)
            mode = "temporal_items"
            ordering = "explicit_order" if all(x.get("order") is not None for x in proof.get("temporal_items", [])) else "source_order"
        else:
            diagnostics.append(make_diagnostic(
                code="PROOF_UNGROUNDED",
                severity="error",
                owner="proof",
                message="Timeline expression requires structured Proof.temporal_items or Slide.action_refs.",
                artifact={"deck_id": deck["deck_id"], "slide_id": sid},
                details={"proof_refs": slide.get("proof_refs", []), "action_refs": action_refs},
                repair={"strategy": "repair_proof", "target_owner": "proof", "notes": "Resolve milestones/actions explicitly; the timeline compiler must not invent stages."},
            ))
            continue

        gate_mode = any(item.get("gate") for item in items)
        status_mode = bool(action_refs) or any(item.get("status") not in {None, "planned", "not_started"} for item in items)
        timeline_kind = _timeline_kind(proof or {}, bool(action_refs))
        time_period = (proof or {}).get("time", {}).get("period")
        data_binding = {
            "mode": mode,
            "source_refs": sorted(source_refs),
            "status": "resolved",
        }
        if proof:
            data_binding["proof_ref"] = proof["id"]
        if action_refs:
            data_binding["action_refs"] = action_refs

        contract = {
            "schema_version": "0.1.0",
            "slide_id": sid,
            "target_region": "primary",
            "expression_id": "milestone-timeline",
            "timeline_kind": timeline_kind,
            "data_binding": data_binding,
            "time_semantics": {
                "ordering": ordering,
                "gate_mode": gate_mode,
                "status_mode": status_mode,
            },
            "items": items,
            "layout": {
                "direction": "left_to_right",
                "strategy": "alternating_sequence" if len(items) >= 3 else "equal_sequence",
                "track_box": _box(0.06, 0.48, 0.88, 0.04),
                "wrap": False,
            },
            "style": {
                "connector": "line",
                "marker": "diamond" if gate_mode else "node",
                "status_encoding": "semantic_color" if status_mode else "none",
                "gate_treatment": "diamond" if gate_mode else "none",
            },
            "fidelity": {
                "preserve_order": True,
                "preserve_labels": True,
                "allow_synthetic_items": False,
            },
        }
        if time_period:
            contract["time_semantics"]["period"] = time_period

        for err in validator.iter_errors(contract):
            where = ".".join(str(x) for x in err.absolute_path) or "<root>"
            diagnostics.append(make_diagnostic(
                code="PROOF_EXPRESSION_MISMATCH",
                severity="error",
                owner="visual",
                message="Compiled timeline contract failed schema validation.",
                artifact={"deck_id": deck["deck_id"], "slide_id": sid, "proof_id": proof["id"] if proof else ""},
                details={"schema_path": where, "schema_error": err.message},
                repair={"strategy": "repair_proof", "target_owner": "proof", "notes": "Repair timeline item semantics or timeline compiler mapping."},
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
        print("FAIL timeline compile")
        for diagnostic in diagnostics:
            print(json.dumps(diagnostic, ensure_ascii=False))
        return 1
    print(json.dumps(contracts, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
