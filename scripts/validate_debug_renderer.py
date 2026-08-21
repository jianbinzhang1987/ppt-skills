#!/usr/bin/env python3
from __future__ import annotations

import tempfile
from pathlib import Path

from build_resolution_plan_v2 import build_fixture as build_resolution_plan
from render_compiled_debug import render_fixture
from select_expressions import ROOT
from validate_compiled_deck_promotion import _resolved_result


def validate_all():
    errors = []
    passed = 0
    total = 3
    fixture = ROOT / "fixtures" / "ceo-strategy"

    # 1. Production mode must refuse an unresolved deck.
    with tempfile.TemporaryDirectory(prefix="ppt-skills-debug-block-") as tmp:
        try:
            render_fixture(fixture, Path(tmp), results=[], allow_unresolved=False)
            errors.append("production debug renderer accepted resolution_required deck")
        except RuntimeError:
            passed += 1

    # 2. QA mode may render unresolved contracts, but must mark them visibly.
    with tempfile.TemporaryDirectory(prefix="ppt-skills-debug-qa-") as tmp:
        compiled, files, index = render_fixture(
            fixture,
            Path(tmp),
            results=[],
            allow_unresolved=True,
        )
        watermark_count = 0
        for path in files:
            text = path.read_text(encoding="utf-8")
            if "UNRESOLVED · QA PREVIEW" in text:
                watermark_count += 1
            if not text.lstrip().startswith("<svg"):
                errors.append(f"QA debug output is not SVG: {path.name}")
        if (
            compiled["build_status"] != "resolution_required"
            or len(files) != 10
            or watermark_count == 0
            or not index.exists()
        ):
            errors.append(
                f"QA debug render mismatch: status={compiled['build_status']} files={len(files)} watermarks={watermark_count}"
            )
        else:
            passed += 1

    # 3. Verified synthetic Results promote the deck; production render has no unresolved watermark.
    requests, diagnostics = build_resolution_plan(fixture)
    if diagnostics:
        errors.append("CEO fixture resolution plan has diagnostics")
    else:
        results = [_resolved_result(request) for request in requests]
        with tempfile.TemporaryDirectory(prefix="ppt-skills-debug-prod-") as tmp:
            compiled, files, index = render_fixture(
                fixture,
                Path(tmp),
                results=results,
                allow_unresolved=False,
            )
            watermark_count = sum(
                "UNRESOLVED · QA PREVIEW" in path.read_text(encoding="utf-8")
                for path in files
            )
            if (
                compiled["build_status"] != "render_ready"
                or len(files) != 10
                or watermark_count != 0
                or not index.exists()
            ):
                errors.append(
                    f"production debug render mismatch: status={compiled['build_status']} files={len(files)} watermarks={watermark_count}"
                )
            else:
                passed += 1

    return errors, {"passed": passed, "total": total}


def main() -> int:
    errors, stats = validate_all()
    if errors:
        print(f"FAIL debug renderer: {stats['passed']}/{stats['total']}")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"PASS debug renderer: {stats['passed']}/{stats['total']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
