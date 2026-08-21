#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from jsonschema import Draft202012Validator

from select_expressions import ROOT, load


def _validate(instance: dict, schema_name: str, label: str):
    schema = load(ROOT / "schemas" / schema_name)
    errors = []
    for error in Draft202012Validator(schema).iter_errors(instance):
        where = ".".join(str(part) for part in error.absolute_path) or "<root>"
        errors.append(f"{label}:{where}: {error.message}")
    return errors


def _message_body(contract: dict):
    content = contract.get("content", {})
    bindings = contract.get("region_bindings", {})
    primary_content = (bindings.get("primary") or {}).get("content")
    if primary_content == "decision" and content.get("decision"):
        decision = content["decision"]
        lines = []
        if decision.get("question"):
            lines.append(decision["question"])
        for index, ask in enumerate(decision.get("asks", []), 1):
            label = ask.get("label")
            if label:
                lines.append(f"{index}. {label}")
        return "\n".join(lines)
    if primary_content == "purpose" and content.get("purpose"):
        return "\n".join(str(value) for value in content["purpose"].values() if value)
    if content.get("actions"):
        lines = []
        for action in content["actions"]:
            text = action.get("text")
            if text:
                lines.append(text)
        return "\n".join(lines)
    return ""


def _slot_text(slide: dict, slot_kind: str):
    if slot_kind == "headline":
        return (slide.get("claim") or {}).get("text", "")
    if slot_kind == "body":
        internal = slide.get("internal_contract", {})
        if internal.get("compiler") != "message":
            return ""
        return _message_body(internal.get("contract", {}))
    return ""


def build_execution_plan(compiled_deck: dict, template_catalog: dict, match_plan: dict):
    errors = []
    errors.extend(_validate(compiled_deck, "compiled-deck.schema.json", "compiled-deck"))
    errors.extend(_validate(template_catalog, "template-slide-catalog.schema.json", "template-catalog"))
    errors.extend(_validate(match_plan, "template-match-plan.schema.json", "template-match-plan"))
    if errors:
        raise ValueError("template execution inputs invalid: " + "; ".join(errors))
    if compiled_deck["deck_id"] != match_plan["deck_id"]:
        raise ValueError("template match plan deck_id does not match compiled deck")
    if template_catalog["source"]["deck_sha256"] != match_plan["template_source"]["deck_sha256"]:
        raise ValueError("template match plan source hash does not match Template Catalog")

    slides_by_id = {slide["slide_id"]: slide for slide in compiled_deck["slides"]}
    templates = {template["id"]: template for template in template_catalog["templates"]}
    rows = []
    counts = Counter()

    for matched in match_plan["slides"]:
        slide_id = matched["slide_id"]
        slide = slides_by_id.get(slide_id)
        if slide is None:
            raise ValueError(f"template match plan references unknown slide_id={slide_id}")

        if matched["status"] == "semantic_fallback":
            row = {"slide_id": slide_id, "route": "semantic_fallback", "fills": [], "reasons": list(matched.get("reasons", []))}
        elif matched["status"] == "selection_required":
            row = {"slide_id": slide_id, "route": "selection_required", "fills": [], "reasons": list(matched.get("reasons", []))}
        else:
            template_id = matched.get("selected_template_id")
            template = templates.get(template_id)
            if template is None:
                raise ValueError(f"selected template_id={template_id} is missing from Template Catalog")
            capability = matched["required_capability"]
            blocking_reasons = []
            if capability != "text":
                blocking_reasons.append(
                    f"Text-only Template Executor does not support capability={capability}; source content must not be preserved as replacement data."
                )
            observed = template.get("observed", {})
            if observed.get("chart_count", 0) or observed.get("table_count", 0):
                blocking_reasons.append("Text-only Template Executor refuses source slides containing charts/tables to prevent stale factual content leakage.")
            if observed.get("picture_count", 0) and template.get("preservation", {}).get("existing_media_policy", "forbid") != "brand_decorative_only":
                blocking_reasons.append("Source slide contains pictures without explicit brand_decorative_only preservation approval.")

            fills = []
            if not blocking_reasons:
                for slot in template.get("slots", []):
                    if not slot.get("editable"):
                        continue
                    slot_kind = slot.get("kind")
                    source_target = slot.get("source_target", {})
                    expected_kind = source_target.get("expected_kind")
                    if slot_kind not in {"headline", "body"}:
                        blocking_reasons.append(
                            f"Editable slot={slot.get('id')} kind={slot_kind} is unsupported by text-only executor."
                        )
                        continue
                    if expected_kind != "text_shape":
                        blocking_reasons.append(
                            f"Editable text slot={slot.get('id')} is not bound to expected_kind=text_shape."
                        )
                        continue
                    text = _slot_text(slide, slot_kind)
                    if slot.get("required") and not text:
                        blocking_reasons.append(
                            f"Required template slot={slot.get('id')} has no resolved display text."
                        )
                        continue
                    limit = slot.get("max_text_chars")
                    if limit is not None and len(text) > limit:
                        blocking_reasons.append(
                            f"Template slot={slot.get('id')} text chars={len(text)} exceeds reviewed max={limit}."
                        )
                        continue
                    fills.append({
                        "slot_id": slot["id"],
                        "shape_id": source_target["shape_id"],
                        "operation": "set_text",
                        "text": text,
                    })

            if blocking_reasons:
                row = {
                    "slide_id": slide_id,
                    "route": "executor_blocked",
                    "template_id": template_id,
                    "source_slide_order": template["source_slide_order"],
                    "preservation": template.get("preservation", {}),
                    "fills": [],
                    "reasons": blocking_reasons,
                }
            else:
                row = {
                    "slide_id": slide_id,
                    "route": "template_clone_text",
                    "template_id": template_id,
                    "source_slide_order": template["source_slide_order"],
                    "preservation": template.get("preservation", {}),
                    "fills": fills,
                    "reasons": ["Reviewed template match is executable by the current text-only OOXML clone/fill backend."],
                }
        rows.append(row)
        counts[row["route"]] += 1

    result = {
        "schema_version": "0.1.0",
        "deck_id": compiled_deck["deck_id"],
        "template_source": {
            "deck_path": template_catalog["source"]["deck_path"],
            "deck_sha256": template_catalog["source"]["deck_sha256"],
        },
        "slides": rows,
        "summary": {
            "template_clone_text": counts["template_clone_text"],
            "semantic_fallback": counts["semantic_fallback"],
            "selection_required": counts["selection_required"],
            "executor_blocked": counts["executor_blocked"],
        },
    }
    validation_errors = _validate(result, "template-execution-plan.schema.json", "template-execution-plan")
    if validation_errors:
        raise ValueError("template execution plan invalid: " + "; ".join(validation_errors))
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("compiled_deck")
    parser.add_argument("template_catalog")
    parser.add_argument("match_plan")
    parser.add_argument("-o", "--output")
    args = parser.parse_args()
    result = build_execution_plan(
        load(Path(args.compiled_deck).expanduser().resolve()),
        load(Path(args.template_catalog).expanduser().resolve()),
        load(Path(args.match_plan).expanduser().resolve()),
    )
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).expanduser().resolve().write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    return 2 if result["summary"]["selection_required"] or result["summary"]["executor_blocked"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
