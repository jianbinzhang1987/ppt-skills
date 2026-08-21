#!/usr/bin/env python3
from __future__ import annotations

from validate_debug_renderer import validate_all as validate_debug_renderer
from validate_end_to_end_product_launch import validate_all as validate_e2e_product_launch
from validate_native_pptx import validate_all as validate_native_product_launch
from validate_native_pptx_all import validate_all as validate_native_all
from validate_rendered_output_qa import validate_all as validate_rendered_output_qa
from validate_theme_cross_compile import validate_all as validate_theme_cross_compile
from validate_template_clone_text import validate_all as validate_template_clone_text
from validate_visual_critic import validate_all as validate_visual_critic
from validate_visual_repair_loop import validate_all as validate_visual_repair_loop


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
    ok &= _case("debug renderer promotion gate", validate_debug_renderer)
    ok &= _case("product-launch real source e2e", validate_e2e_product_launch)
    ok &= _case("native PPTX product-launch", validate_native_product_launch)
    ok &= _case("native PPTX all fixtures", validate_native_all)
    ok &= _case("rendered-output QA", validate_rendered_output_qa)
    ok &= _case("three-theme cross compile", validate_theme_cross_compile)
    ok &= _case("reviewed template text clone", validate_template_clone_text)
    ok &= _case("visual critic", validate_visual_critic)
    ok &= _case("visual repair loop", validate_visual_repair_loop)
    print("\nRENDERING REGRESSION PASS" if ok else "\nRENDERING REGRESSION FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
