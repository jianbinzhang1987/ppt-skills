#!/usr/bin/env python3
from __future__ import annotations

from resolution_results import validate_result
from select_expressions import ROOT, load


def validate_cases():
    cases = load(ROOT / "tests" / "resolution-result-cases.json")
    failures = []
    passed = 0
    for case in cases:
        errors = validate_result(case["request"], case["result"])
        actual_valid = not errors
        if actual_valid == case["expect_valid"]:
            passed += 1
        else:
            failures.append({
                "id": case["id"],
                "expect_valid": case["expect_valid"],
                "actual_valid": actual_valid,
                "errors": errors,
            })
    return passed, len(cases), failures


def main() -> int:
    passed, total, failures = validate_cases()
    print(f"resolution result gate: {passed}/{total} ({100.0 * passed / total:.1f}%)")
    if failures:
        print("FAILURES")
        for failure in failures:
            print(f"- {failure}")
        return 1
    print("PASS all resolution result cases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
