#!/usr/bin/env python3
from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

from project_design import resolve_project_design
from select_expressions import ROOT, load


def _write(path: Path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def validate_all():
    errors = []
    passed = 0
    total = 4
    source = ROOT / "fixtures" / "ceo-strategy"

    # 1. Existing fixture uses reviewed local overrides.
    result = resolve_project_design(source)
    if (
        result["status"] != "resolved"
        or result["brand_source"] != "project_override"
        or result["lock_source"] != "project_override"
    ):
        errors.append(f"existing fixture did not resolve local overrides: {result}")
    else:
        passed += 1

    with tempfile.TemporaryDirectory(prefix="ppt-skills-project-design-") as tmp:
        root = Path(tmp)

        # 2. Catalog-only project resolves canonical Brand Pack and compiles Deck Lock.
        catalog_only = root / "catalog-only"
        shutil.copytree(source, catalog_only)
        (catalog_only / "brand-pack.json").unlink()
        (catalog_only / "deck-lock.json").unlink()
        deck = load(catalog_only / "deck-brief.json")
        deck["brand"] = {"pack_ref": "business_blue_v1", "family": "business_blue"}
        _write(catalog_only / "deck-brief.json", deck)
        result = resolve_project_design(catalog_only)
        if (
            result["status"] != "resolved"
            or result["brand_source"] != "catalog"
            or result["lock_source"] != "compiled"
            or result["brand"]["id"] != "business_blue_v1"
            or result["deck_lock"]["brand_pack_ref"] != "business_blue_v1"
        ):
            errors.append(f"catalog-only project failed design resolution: {result}")
        else:
            passed += 1

        # 3. Local Brand Pack conflicting with Deck Brief must fail.
        conflict = root / "brand-conflict"
        shutil.copytree(source, conflict)
        deck = load(conflict / "deck-brief.json")
        deck["brand"] = {"pack_ref": "government_red_v1", "family": "government_formal"}
        _write(conflict / "deck-brief.json", deck)
        result = resolve_project_design(conflict)
        if result["status"] != "failed" or not any("conflicts with Deck Brief" in error for error in result["errors"]):
            errors.append(f"conflicting local Brand Pack was not rejected: {result}")
        else:
            passed += 1

        # 4. Local Deck Lock conflicting with resolved canonical Brand Pack must fail.
        lock_conflict = root / "lock-conflict"
        shutil.copytree(source, lock_conflict)
        (lock_conflict / "brand-pack.json").unlink()
        deck = load(lock_conflict / "deck-brief.json")
        deck["brand"] = {"pack_ref": "technology_green_v1", "family": "technology_green"}
        _write(lock_conflict / "deck-brief.json", deck)
        result = resolve_project_design(lock_conflict)
        if result["status"] != "failed" or not any("Deck Lock brand_pack_ref" in error for error in result["errors"]):
            errors.append(f"conflicting local Deck Lock was not rejected: {result}")
        else:
            passed += 1

    return errors, {"passed": passed, "total": total}


def main() -> int:
    errors, stats = validate_all()
    if errors:
        print(f"FAIL project design resolver: {stats['passed']}/{stats['total']}")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"PASS project design resolver: {stats['passed']}/{stats['total']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
