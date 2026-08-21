#!/usr/bin/env python3
from __future__ import annotations

from validate_brand_catalog import validate_all as validate_brand_catalog
from validate_brand_pack_draft import validate_all as validate_brand_pack_draft
from validate_brand_pack_selector import validate_all as validate_brand_pack_selector
from validate_reference_deck_analyzer import validate_all as validate_reference_deck_analyzer
from validate_reference_layout_promotion import validate_all as validate_reference_layout_promotion
from validate_skill import validate_all as validate_skill
from validate_theme_preview import validate_all as validate_theme_preview
from validate_template_matching import validate_all as validate_template_matching


def _case(name, fn):
    errors, stats = fn()
    if errors:
        print(f"FAIL {name}: {stats}")
        for error in errors:
            print(f"- {error}")
        return False
    print(f"PASS {name}: {stats}")
    return True


def main() -> int:
    ok = True
    ok &= _case("brand catalog", validate_brand_catalog)
    ok &= _case("Brand Pack selector", validate_brand_pack_selector)
    ok &= _case("reference deck analyzer + design profile + reviewed Brand Pack roundtrip", validate_reference_deck_analyzer)
    ok &= _case("controlled Brand Pack draft", validate_brand_pack_draft)
    ok &= _case("reference layout promotion gate", validate_reference_layout_promotion)
    ok &= _case("theme preview/comparison", validate_theme_preview)
    ok &= _case("reviewed template matching", validate_template_matching)
    ok &= _case("ppt skill structure", validate_skill)
    print("\nREFERENCE REGRESSION PASS" if ok else "\nREFERENCE REGRESSION FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
