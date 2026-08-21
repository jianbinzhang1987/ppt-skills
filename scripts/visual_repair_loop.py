#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from jsonschema import Draft202012Validator

from select_expressions import ROOT, load
from visual_repair_planner import build_plan


def _fingerprints(report: dict):
    values = []
    for diagnostic in report.get("diagnostics", []):
        artifact = diagnostic.get("artifact", {})
        target = artifact.get("slide_id") or artifact.get("layout_id") or "deck"
        values.append(f"{diagnostic['code']}:{diagnostic['owner']}:{target}")
    return sorted(set(values))


def _completed(report: dict, minimum_score: float):
    if report.get("status") not in {"pass", "pass_with_warnings"}:
        return False
    if report.get("score", 0) < minimum_score:
        return False
    return not any(d.get("severity") in {"error", "fatal"} for d in report.get("diagnostics", [])) and not report.get("diagnostics")


def _validate(state: dict):
    schema = load(ROOT / "schemas" / "visual-repair-loop-state.schema.json")
    errors = [error.message for error in Draft202012Validator(schema).iter_errors(state)]
    if errors:
        raise ValueError("visual repair loop state schema invalid: " + "; ".join(errors))
    return state


def start(report: dict, max_iterations: int = 3, minimum_score: float = 88.0):
    plan = build_plan(report, iteration=1, max_iterations=max_iterations, minimum_score=minimum_score)
    fps = _fingerprints(report)
    status = "active"
    stop_reason = None
    if report.get("status") == "environment_blocked":
        status = "environment_blocked"
        stop_reason = "Rendered visual QA environment is unavailable; no repair decision was fabricated."
    elif _completed(report, minimum_score):
        status = "completed"
        stop_reason = "Critic passed with no actionable diagnostics and score met threshold."
    elif report.get("status") == "failed" and plan.get("status") == "manual_review":
        status = "manual_review"
        stop_reason = "Hard render failure requires manual review."

    state = {
        "schema_version": "0.1.0",
        "deck_id": report["deck_id"],
        "status": status,
        "max_iterations": max_iterations,
        "minimum_score": minimum_score,
        "iterations": [{
            "iteration": 1,
            "critic_status": report["status"],
            "score": report.get("score", 0),
            "diagnostic_fingerprints": fps,
            "cleared": [],
            "added": fps,
            "plan_status": plan["status"],
            "actions_count": len(plan.get("actions", [])),
        }],
        **({"stop_reason": stop_reason} if stop_reason else {}),
    }
    return _validate(state), plan


def advance(state: dict, report: dict):
    if state["deck_id"] != report["deck_id"]:
        raise ValueError(f"repair loop deck mismatch state={state['deck_id']} report={report['deck_id']}")
    if state["status"] in {"completed", "manual_review", "environment_blocked"}:
        raise ValueError(f"repair loop is terminal: status={state['status']}")

    iteration = len(state["iterations"]) + 1
    plan = build_plan(
        report,
        iteration=iteration,
        max_iterations=state["max_iterations"],
        minimum_score=state["minimum_score"],
    )
    previous = state["iterations"][-1]
    previous_fps = set(previous["diagnostic_fingerprints"])
    current_fps = set(_fingerprints(report))
    score_delta = round(float(report.get("score", 0)) - float(previous["score"]), 1)
    entry = {
        "iteration": iteration,
        "critic_status": report["status"],
        "score": report.get("score", 0),
        "score_delta": score_delta,
        "diagnostic_fingerprints": sorted(current_fps),
        "cleared": sorted(previous_fps - current_fps),
        "added": sorted(current_fps - previous_fps),
        "plan_status": plan["status"],
        "actions_count": len(plan.get("actions", [])),
    }
    state = {**state, "iterations": state["iterations"] + [entry]}
    state.pop("stop_reason", None)

    if report.get("status") == "environment_blocked":
        state["status"] = "environment_blocked"
        state["stop_reason"] = "Rendered visual QA environment became unavailable."
    elif _completed(report, state["minimum_score"]):
        state["status"] = "completed"
        state["stop_reason"] = "Critic passed with no actionable diagnostics and score met threshold."
    elif iteration >= state["max_iterations"]:
        state["status"] = "manual_review"
        state["stop_reason"] = "Maximum repair iterations reached."
    else:
        stagnant = 0
        for current, previous_entry in zip(reversed(state["iterations"][1:]), reversed(state["iterations"][:-1])):
            same_diagnostics = current["diagnostic_fingerprints"] == previous_entry["diagnostic_fingerprints"]
            no_score_gain = float(current.get("score_delta", 0)) < 1.0
            if same_diagnostics and no_score_gain:
                stagnant += 1
            else:
                break
        if stagnant >= 2:
            state["status"] = "manual_review"
            state["stop_reason"] = "Two consecutive repair iterations produced no meaningful visual improvement."
        else:
            state["status"] = "active"

    return _validate(state), plan


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("critic_report")
    parser.add_argument("--state")
    parser.add_argument("--max-iterations", type=int, default=3)
    parser.add_argument("--minimum-score", type=float, default=88.0)
    parser.add_argument("--state-output")
    parser.add_argument("--plan-output")
    args = parser.parse_args()
    report = load(Path(args.critic_report))
    if args.state:
        state, plan = advance(load(Path(args.state)), report)
    else:
        state, plan = start(report, args.max_iterations, args.minimum_score)

    if args.state_output:
        Path(args.state_output).write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        print(json.dumps(state, ensure_ascii=False, indent=2))
    if args.plan_output:
        Path(args.plan_output).write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    return 1 if state["status"] == "manual_review" else 0


if __name__ == "__main__":
    raise SystemExit(main())
