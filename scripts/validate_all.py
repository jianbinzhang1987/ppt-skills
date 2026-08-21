#!/usr/bin/env python3
"""Run presentation fixture validation as a lightweight regression suite."""

from __future__ import annotations

import sys
from pathlib import Path

from validate_fixture import ROOT, validate_fixture


def main() -> int:
    fixtures_root = ROOT / "fixtures"
    fixture_dirs = sorted(
        p for p in fixtures_root.iterdir()
        if p.is_dir() and (p / "deck-brief.json").exists()
    )

    if not fixture_dirs:
        print("FAIL no fixtures found")
        return 1

    failed = 0
    for fixture in fixture_dirs:
        errors, stats = validate_fixture(fixture)
        if errors:
            failed += 1
            print(f"FAIL {fixture.name}")
            for error in errors:
                print(f"- {error}")
            continue

        print(f"PASS {fixture.name}")
        print(
            f"- slides={stats['slides']} proofs={stats['proofs']} actions={stats['actions']} "
            f"sources={stats['sources']} compositions={len(stats['composition_families'])}"
        )

    if failed:
        print(f"\n{failed}/{len(fixture_dirs)} fixtures failed")
        return 1

    print(f"\nPASS all {len(fixture_dirs)} fixtures")
    return 0


if __name__ == "__main__":
    sys.exit(main())
