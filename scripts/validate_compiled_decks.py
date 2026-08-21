#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path

from compile_deck import compile_fixture
from select_expressions import ROOT


def validate_all():
    errors = []
    fixtures = sorted(
        p for p in (ROOT / "fixtures").iterdir()
        if p.is_dir() and (p / "deck-brief.json").exists()
    )
    total_slides = 0
    total_requests = 0
    total_pending = 0

    for fixture in fixtures:
        deck = compile_fixture(fixture)
        total_slides += len(deck["slides"])
        total_requests += len(deck["resolution_requests"])
        if deck["diagnostics"]:
            errors.append(f"{fixture.name}: compiled deck has diagnostics without supplied resolution results")
        if len(deck["slides"]) != 10:
            errors.append(f"{fixture.name}: compiled deck lost slides")
        if deck["resolution_results"]:
            errors.append(f"{fixture.name}: compiled deck invented resolution results")

        unresolved = 0
        for slide in deck["slides"]:
            if slide["readiness"] == "contract_ready":
                if slide["promotion_status"] != "not_required":
                    errors.append(
                        f"{fixture.name}/{slide['slide_id']}: contract-ready slide should not require promotion"
                    )
                if slide["resolution_request_ids"]:
                    errors.append(
                        f"{fixture.name}/{slide['slide_id']}: contract-ready slide unexpectedly has resolution requests"
                    )
            else:
                unresolved += 1
                total_pending += 1
                if slide["promotion_status"] != "pending":
                    errors.append(
                        f"{fixture.name}/{slide['slide_id']}: unresolved slide without results must remain pending"
                    )
                if not slide["resolution_request_ids"]:
                    errors.append(
                        f"{fixture.name}/{slide['slide_id']}: unresolved slide lacks resolution request IDs"
                    )
            if slide["resolution_result_ids"]:
                errors.append(
                    f"{fixture.name}/{slide['slide_id']}: result IDs appeared without supplied results"
                )

        if unresolved:
            if deck["build_status"] != "resolution_required":
                errors.append(
                    f"{fixture.name}: unresolved compiled deck should be resolution_required, got={deck['build_status']}"
                )
        elif deck["build_status"] != "render_ready":
            errors.append(f"{fixture.name}: fully resolved compiled deck should be render_ready")

        if unresolved != len(deck["resolution_requests"]):
            errors.append(
                f"{fixture.name}: unresolved slide count={unresolved} does not match request count={len(deck['resolution_requests'])}"
            )

    return errors, {
        "fixtures": len(fixtures),
        "slides": total_slides,
        "requests": total_requests,
        "pending": total_pending,
    }


def main() -> int:
    errors, stats = validate_all()
    if errors:
        print("FAIL compiled deck promotion baseline")
        for error in errors:
            print(f"- {error}")
        return 1
    print("PASS compiled deck promotion baseline")
    print(
        f"- fixtures={stats['fixtures']} slides={stats['slides']} "
        f"requests={stats['requests']} pending={stats['pending']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
