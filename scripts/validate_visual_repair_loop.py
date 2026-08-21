#!/usr/bin/env python3
from __future__ import annotations

from visual_repair_loop import advance, start


def _diag(code, owner, slide_id, strategy, severity="warning"):
    return {
        "schema_version": "0.1.0",
        "code": code,
        "severity": severity,
        "owner": owner,
        "artifact": {"deck_id": "repair_loop_001", "slide_id": slide_id},
        "message": code,
        "repair": {"strategy": strategy, "target_owner": owner, "notes": code},
    }


def _report(score, diagnostics, status="repair_required", deck_id="repair_loop_001"):
    return {
        "schema_version": "0.1.0",
        "deck_id": deck_id,
        "status": status,
        "score": score,
        "render_qa_status": "pass",
        "dimensions": {
            "render_integrity": 100,
            "brand": 100,
            "whitespace": 100,
            "hierarchy": 100,
            "balance": 100,
            "rhythm": 100,
        },
        "slides": [],
        "diagnostics": diagnostics,
        "environment": {},
    }


def validate_all():
    errors = []
    d1 = _diag("DENSITY_CONFLICT", "layout", "s02", "reflow")
    d2 = _diag("DECK_REPETITION", "deck", "s04", "repair_deck_rhythm")
    first = _report(72, [d1, d2])
    state, plan = start(first, max_iterations=4, minimum_score=88)
    if state["status"] != "active" or len(plan["actions"]) != 2:
        errors.append(f"first repair iteration should be active with two actions: state={state['status']} actions={len(plan['actions'])}")

    second = _report(82, [d2])
    state, plan = advance(state, second)
    if state["status"] != "active":
        errors.append(f"improved but unresolved iteration should stay active: {state['status']}")
    last = state["iterations"][-1]
    if last.get("score_delta") != 10.0 or not any("DENSITY_CONFLICT" in fp for fp in last.get("cleared", [])):
        errors.append(f"loop did not record improvement/cleared diagnostics: {last}")

    third = _report(94, [], status="pass")
    state, plan = advance(state, third)
    if state["status"] != "completed" or plan["status"] != "no_repair_needed":
        errors.append(f"clean high-score report must complete loop: state={state['status']} plan={plan['status']}")

    stagnant = _report(70, [d1])
    stagnant_state, _ = start(stagnant, max_iterations=5, minimum_score=88)
    stagnant_state, _ = advance(stagnant_state, _report(70.2, [d1]))
    stagnant_state, _ = advance(stagnant_state, _report(70.4, [d1]))
    if stagnant_state["status"] != "manual_review":
        errors.append(f"two stagnant iterations must escalate: {stagnant_state['status']}")

    mismatch_state, _ = start(first, max_iterations=3, minimum_score=88)
    try:
        advance(mismatch_state, _report(90, [], status="pass", deck_id="other_deck"))
        errors.append("deck mismatch should raise")
    except ValueError:
        pass

    blocked = _report(0, [], status="environment_blocked")
    blocked["render_qa_status"] = "environment_blocked"
    blocked_state, blocked_plan = start(blocked)
    if blocked_state["status"] != "environment_blocked" or blocked_plan["status"] != "environment_blocked":
        errors.append("environment-blocked loop must remain explicit")

    return errors, {"cases": 5}


def main() -> int:
    errors, stats = validate_all()
    if errors:
        print(f"FAIL visual repair loop: {stats}")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"PASS visual repair loop: {stats}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
