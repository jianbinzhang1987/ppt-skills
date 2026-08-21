#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

from jsonschema import Draft202012Validator

from select_expressions import ROOT, load


SOURCE_OF_TRUTH = {
    "BRAND_CONFLICT": "brand_pack",
    "DENSITY_CONFLICT": "region_layout",
    "VISUAL_NOISE": "expression_contract",
    "VISUAL_HIERARCHY": "region_layout",
    "REGION_EMPTY": "expression_contract",
    "VISUAL_BALANCE": "region_layout",
    "DECK_REPETITION": "deck_rhythm",
    "RHYTHM_OVERLOAD": "deck_rhythm",
    "RENDER_OVERFLOW": "renderer",
}

PRIORITY = {
    "fatal": "critical",
    "error": "critical",
    "warning": "high",
    "info": "low",
}


def _verification_for(code: str):
    return {
        "BRAND_CONFLICT": ["re-render slide", "background luminance matches Brand Pack expectation", "brand tokens unchanged unless Brand owner edits them"],
        "DENSITY_CONFLICT": ["rerun content budget", "re-render slide", "page activity returns inside whitespace target without font shrinking"],
        "VISUAL_NOISE": ["re-render slide", "page activity and tonal spread decrease while evidence remains intact"],
        "VISUAL_HIERARCHY": ["re-render slide", "headline region has visible activity", "claim text remains unchanged"],
        "REGION_EMPTY": ["recompile expression", "re-render slide", "primary region contains the intended evidence object"],
        "VISUAL_BALANCE": ["recompile region layout", "re-render slide", "visual balance returns within composition threshold"],
        "DECK_REPETITION": ["recompile deck rhythm", "re-render neighboring slides", "adjacent visual similarity decreases without changing claims"],
        "RHYTHM_OVERLOAD": ["reselect composition for one or more affected slides", "re-render deck montage", "composition streak falls below threshold"],
        "RENDER_OVERFLOW": ["rerun renderer", "rendered edge activity/crop issue is cleared", "OOXML/package validation still passes"],
    }.get(code, ["re-run compiler", "re-render output", "critic diagnostic clears"])


def build_plan(report: dict, iteration: int = 1, max_iterations: int = 3, minimum_score: float = 88.0):
    deck_id = report["deck_id"]
    if report["status"] == "environment_blocked":
        result = {
            "schema_version": "0.1.0",
            "deck_id": deck_id,
            "iteration": iteration,
            "status": "environment_blocked",
            "actions": [],
            "stop_condition": {"max_iterations": max_iterations, "require_no_errors": True, "minimum_score": minimum_score},
        }
        return result

    groups = defaultdict(list)
    for diagnostic in report.get("diagnostics", []):
        key = (
            diagnostic["code"],
            diagnostic["owner"],
            diagnostic.get("repair", {}).get("strategy", "manual_review"),
            diagnostic.get("repair", {}).get("target_owner", diagnostic["owner"]),
            diagnostic["severity"],
        )
        groups[key].append(diagnostic)

    actions = []
    for index, (key, diagnostics) in enumerate(sorted(groups.items(), key=lambda item: item[0]), 1):
        code, owner, strategy, target_owner, severity = key
        slide_ids = sorted({d.get("artifact", {}).get("slide_id") for d in diagnostics if d.get("artifact", {}).get("slide_id")})
        source = SOURCE_OF_TRUTH.get(code, "region_layout")
        automatic = False
        expected = {
            "BRAND_CONFLICT": "Restore rendered background/style to the locked Brand Pack without changing factual content.",
            "DENSITY_CONFLICT": "Reduce visual occupancy through layout/reflow rather than font shrinking.",
            "VISUAL_NOISE": "Reduce non-essential visual complexity while preserving evidence and hierarchy.",
            "VISUAL_HIERARCHY": "Restore a clear headline-to-proof hierarchy without rewriting the claim.",
            "REGION_EMPTY": "Make the selected expression visibly occupy its intended region or reselect the expression upstream.",
            "VISUAL_BALANCE": "Rebalance macro composition while preserving semantic priority.",
            "DECK_REPETITION": "Increase cross-slide visual differentiation while preserving narrative continuity.",
            "RHYTHM_OVERLOAD": "Break long composition streaks using another compatible layout family.",
            "RENDER_OVERFLOW": "Fix backend placement/crop behavior without changing semantic contracts.",
        }.get(code, "Clear the diagnostic without changing claims, proof values, or source lineage.")
        actions.append({
            "id": f"repair.{deck_id}.{iteration}.{index:02d}",
            "priority": PRIORITY.get(severity, "medium"),
            "diagnostic_code": code,
            "owner": target_owner,
            **({"slide_ids": slide_ids} if slide_ids else {}),
            "strategy": strategy,
            "automatic": automatic,
            "source_of_truth": source,
            "expected_effect": expected,
            "verification": _verification_for(code),
        })

    if not actions and report.get("score", 0) >= minimum_score and report.get("status") in {"pass", "pass_with_warnings"}:
        status = "no_repair_needed"
    elif iteration >= max_iterations:
        status = "manual_review"
    else:
        status = "repair_required"

    result = {
        "schema_version": "0.1.0",
        "deck_id": deck_id,
        "iteration": iteration,
        "status": status,
        "actions": actions,
        "stop_condition": {
            "max_iterations": max_iterations,
            "require_no_errors": True,
            "minimum_score": minimum_score,
        },
    }
    validator = Draft202012Validator(load(ROOT / "schemas" / "visual-repair-plan.schema.json"))
    errors = [error.message for error in validator.iter_errors(result)]
    if errors:
        raise ValueError("visual repair plan schema invalid: " + "; ".join(errors))
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("critic_report")
    parser.add_argument("--iteration", type=int, default=1)
    parser.add_argument("--max-iterations", type=int, default=3)
    parser.add_argument("--minimum-score", type=float, default=88.0)
    parser.add_argument("-o", "--output")
    args = parser.parse_args()
    report = load(Path(args.critic_report))
    plan = build_plan(report, args.iteration, args.max_iterations, args.minimum_score)
    text = json.dumps(plan, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
    else:
        print(text)
    return 1 if plan["status"] == "manual_review" else 0


if __name__ == "__main__":
    raise SystemExit(main())
