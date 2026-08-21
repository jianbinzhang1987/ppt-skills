#!/usr/bin/env python3
from __future__ import annotations

from resolve_brand_pack import resolve


def validate_all():
    errors = []

    exact = resolve(pack_ref="business_blue_v1")
    if exact["status"] != "resolved" or exact["selected"]["id"] != "business_blue_v1":
        errors.append(f"exact pack id did not resolve: {exact}")

    alias = resolve(pack_ref="商务蓝")
    if alias["status"] != "resolved" or alias["selected"]["id"] != "business_blue_v1":
        errors.append(f"Chinese Brand Pack alias did not resolve deterministically: {alias}")

    government = resolve(family="government_formal")
    if government["status"] != "resolved" or government["selected"]["id"] != "government_red_v1":
        errors.append(f"government family did not resolve: {government}")

    launch = resolve(use_case="product_launch", delivery_mode="live_stage")
    if launch["status"] != "resolved" or launch["selected"]["id"] != "product_launch_dark_v1":
        errors.append(f"product launch live-stage constraints should uniquely resolve dark launch pack: {launch}")

    ambiguous = resolve(use_case="architecture_review", delivery_mode="meeting")
    ambiguous_ids = {candidate["id"] for candidate in ambiguous["candidates"]}
    if ambiguous["status"] != "selection_required" or not {"technology_architecture_v1", "technology_green_v1"}.issubset(ambiguous_ids):
        errors.append(f"ambiguous architecture style should require explicit selection: {ambiguous}")

    missing = resolve(tags=["nonexistent_theme_tag"])
    if missing["status"] != "not_found" or missing["candidates"]:
        errors.append(f"unsatisfied hard tag constraint should return not_found: {missing}")

    broad = resolve()
    if broad["status"] != "selection_required" or len(broad["candidates"]) < 8:
        errors.append(f"unconstrained Brand Pack selection must not guess one pack: {broad}")

    green = resolve(pack_ref="科技绿")
    if green["status"] != "resolved" or green["selected"]["family"] != "technology_green":
        errors.append(f"technology-green alias did not resolve: {green}")

    return errors, {"cases": 8}


def main() -> int:
    errors, stats = validate_all()
    if errors:
        print(f"FAIL Brand Pack selector: {stats}")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"PASS Brand Pack selector: {stats}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
