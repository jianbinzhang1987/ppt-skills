#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from jsonschema import Draft202012Validator

from select_expressions import ROOT, load


def _validate(instance: dict, schema_name: str, label: str):
    errors = []
    schema = load(ROOT / "schemas" / schema_name)
    for error in Draft202012Validator(schema).iter_errors(instance):
        where = ".".join(str(part) for part in error.absolute_path) or "<root>"
        errors.append(f"{label}:{where}: {error.message}")
    return errors


def build_catalog(reference_profile: dict, review: dict):
    errors = []
    errors.extend(_validate(reference_profile, "reference-deck-profile.schema.json", "reference-profile"))
    errors.extend(_validate(review, "template-slide-review.schema.json", "template-review"))
    if errors:
        return None, errors

    deck_sha = reference_profile["source"]["sha256"]
    if review["source_deck_sha256"] != deck_sha:
        return None, [
            f"Template Review source hash={review['source_deck_sha256']} does not match Reference Deck hash={deck_sha}"
        ]

    source_slides = {slide["order"]: slide for slide in reference_profile["slides"]}
    template_ids = set()
    source_orders = set()
    templates = []
    for reviewed in review["slides"]:
        order = reviewed["slide_order"]
        template_id = reviewed["template_id"]
        if order not in source_slides:
            errors.append(f"Template Review references unknown source slide order={order}")
            continue
        if template_id in template_ids:
            errors.append(f"Template Review duplicate template_id={template_id}")
            continue
        template_ids.add(template_id)
        if reviewed["status"] != "approved":
            continue
        if order in source_orders:
            errors.append(f"Multiple approved templates target source slide order={order}")
            continue
        source_orders.add(order)

        observed = source_slides[order]
        slots = reviewed["slots"]
        slot_ids = [slot["id"] for slot in slots]
        if len(slot_ids) != len(set(slot_ids)):
            errors.append(f"template={template_id}: duplicate slot ids")
            continue
        source_targets = {
            target["shape_id"]: target for target in observed.get("editable_targets", [])
        }
        bound_target_ids = []
        slot_target_error = False
        for slot in slots:
            if not slot.get("editable"):
                continue
            source_target = slot.get("source_target", {})
            shape_id = source_target.get("shape_id")
            target = source_targets.get(shape_id)
            if target is None:
                errors.append(
                    f"template={template_id} slot={slot['id']}: source_target.shape_id={shape_id} does not exist on source slide order={order}"
                )
                slot_target_error = True
                continue
            expected_kind = source_target.get("expected_kind")
            if expected_kind and target.get("kind") != expected_kind:
                errors.append(
                    f"template={template_id} slot={slot['id']}: expected target kind={expected_kind} actual={target.get('kind')}"
                )
                slot_target_error = True
            bound_target_ids.append(shape_id)
        if len(bound_target_ids) != len(set(bound_target_ids)):
            errors.append(f"template={template_id}: multiple editable slots bind the same source shape_id")
            slot_target_error = True

        static_targets = reviewed.get("preserved_static_targets", [])
        static_ids = []
        for static in static_targets:
            shape_id = static["shape_id"]
            target = source_targets.get(shape_id)
            if target is None:
                errors.append(
                    f"template={template_id}: preserved static shape_id={shape_id} does not exist on source slide order={order}"
                )
                slot_target_error = True
                continue
            if target.get("kind") != static.get("expected_kind"):
                errors.append(
                    f"template={template_id}: preserved static shape_id={shape_id} expected kind={static.get('expected_kind')} actual={target.get('kind')}"
                )
                slot_target_error = True
            static_ids.append(shape_id)
        if len(static_ids) != len(set(static_ids)):
            errors.append(f"template={template_id}: duplicate preserved static shape ids")
            slot_target_error = True
        if set(bound_target_ids) & set(static_ids):
            errors.append(f"template={template_id}: a shape cannot be both editable and preserved static")
            slot_target_error = True

        source_text_ids = {
            target["shape_id"] for target in source_targets.values()
            if target.get("kind") == "text_shape"
        }
        covered_text_ids = set(bound_target_ids) | set(static_ids)
        uncovered_text = sorted(source_text_ids - covered_text_ids)
        if uncovered_text:
            errors.append(
                f"template={template_id}: source text shapes are not reviewed as editable/static: {uncovered_text}"
            )
            slot_target_error = True
        if slot_target_error:
            continue
        compatibility = reviewed["compatibility"]
        if not compatibility.get("roles"):
            errors.append(f"template={template_id}: approved template requires at least one role")
            continue
        if not compatibility.get("densities"):
            errors.append(f"template={template_id}: approved template requires density compatibility")
            continue
        if not compatibility.get("capabilities"):
            errors.append(f"template={template_id}: approved template requires fill capabilities")
            continue

        templates.append({
            "id": template_id,
            "source_slide_order": order,
            "source_layout": observed["layout"],
            "geometry_signature": observed["geometry_signature"],
            "observed": {
                "density": observed["density"],
                "text_chars": observed["text_chars"],
                "picture_count": observed["picture_count"],
                "chart_count": observed["chart_count"],
                "table_count": observed["table_count"],
                "shape_count": observed["shape_count"],
            },
            "compatibility": compatibility,
            "slots": slots,
            "capacity": reviewed["capacity"],
            "preserved_static_targets": static_targets,
            "preservation": reviewed["preservation"],
            "fill_policy": {
                "overflow": "semantic_fallback",
                "missing_capability": "semantic_fallback",
                "unsupported_content": "semantic_fallback",
            },
        })

    if errors:
        return None, errors
    catalog = {
        "schema_version": "0.1.0",
        "source": {
            "deck_path": reference_profile["source"]["path"],
            "deck_sha256": deck_sha,
            "slide_count": reference_profile["package"]["slides"],
            "aspect_ratio": reference_profile["slide_size"]["aspect_ratio"],
        },
        "reviewer": review["reviewer"],
        "templates": sorted(templates, key=lambda item: (item["source_slide_order"], item["id"])),
    }
    errors.extend(_validate(catalog, "template-slide-catalog.schema.json", "template-catalog"))
    return (catalog if not errors else None), errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("reference_profile")
    parser.add_argument("review")
    parser.add_argument("-o", "--output")
    args = parser.parse_args()
    profile = load(Path(args.reference_profile).expanduser().resolve())
    review = load(Path(args.review).expanduser().resolve())
    catalog, errors = build_catalog(profile, review)
    if errors:
        print("FAIL template slide catalog")
        for error in errors:
            print(f"- {error}")
        return 1
    text = json.dumps(catalog, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).expanduser().resolve().write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
