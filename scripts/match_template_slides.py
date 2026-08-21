#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from jsonschema import Draft202012Validator

from select_expressions import ROOT, load


CAPABILITY_BY_COMPILER = {
    "message": "text",
    "metric": "metric",
    "chart": "chart",
    "asset": "visual",
    "diagram": "diagram",
    "timeline": "timeline",
    "matrix": "matrix",
    "framework": "framework",
    "document": "document",
}
TEXT_KEYS = {"text", "label", "title", "description", "question", "recommendation", "subtitle", "caption", "name"}


def _validate(instance: dict, schema_name: str, label: str):
    schema = load(ROOT / "schemas" / schema_name)
    errors = []
    for error in Draft202012Validator(schema).iter_errors(instance):
        where = ".".join(str(part) for part in error.absolute_path) or "<root>"
        errors.append(f"{label}:{where}: {error.message}")
    return errors


def _collect_text(value, *, key=None, out=None):
    out = out if out is not None else set()
    if isinstance(value, dict):
        for child_key, child in value.items():
            _collect_text(child, key=child_key, out=out)
    elif isinstance(value, list):
        for child in value:
            _collect_text(child, key=key, out=out)
    elif isinstance(value, str) and key in TEXT_KEYS and value.strip():
        out.add(value.strip())
    return out


def slide_text_chars(slide: dict):
    values = set()
    claim = slide.get("claim") or {}
    if claim.get("text"):
        values.add(claim["text"].strip())
    _collect_text(slide.get("internal_contract", {}).get("contract", {}), out=values)
    return sum(len(value) for value in values)


def required_capability(slide: dict):
    compiler = slide.get("internal_contract", {}).get("compiler")
    return CAPABILITY_BY_COMPILER.get(compiler, compiler or "unknown")


def _candidate(template: dict, slide: dict, capability: str, text_chars: int):
    compatibility = template.get("compatibility", {})
    reasons = []
    role = slide["role"]
    expression = slide["expression"]

    roles = compatibility.get("roles", [])
    if roles and role not in roles:
        return None
    reasons.append("role")

    expression_ids = compatibility.get("expression_ids", [])
    if expression_ids:
        if expression["id"] not in expression_ids:
            return None
        reasons.append("exact_expression")

    expression_families = compatibility.get("expression_families", [])
    if expression_families:
        if expression["family"] not in expression_families:
            return None
        reasons.append("expression_family")

    compositions = compatibility.get("composition_families", [])
    if compositions:
        if expression["composition_family"] not in compositions:
            return None
        reasons.append("composition")

    densities = compatibility.get("densities", [])
    if densities and expression["estimated_density"] not in densities:
        return None
    reasons.append("density")

    capabilities = compatibility.get("capabilities", [])
    if capability not in capabilities:
        return None
    reasons.append("capability")

    max_total = template.get("capacity", {}).get("max_total_text_chars")
    if max_total is not None and text_chars > max_total:
        return None
    if max_total is not None:
        reasons.append("text_capacity")

    claim_text = (slide.get("claim") or {}).get("text", "")
    headline_slots = [slot for slot in template.get("slots", []) if slot.get("kind") == "headline"]
    headline_limits = [slot.get("max_text_chars") for slot in headline_slots if slot.get("max_text_chars")]
    if headline_limits and len(claim_text) > max(headline_limits):
        return None
    if headline_limits:
        reasons.append("headline_capacity")

    score = 0
    score += 5 if "exact_expression" in reasons else 0
    score += 3 if "expression_family" in reasons else 0
    score += 2 if "composition" in reasons else 0
    score += 1 if "density" in reasons else 0
    score += 1 if "capability" in reasons else 0
    score += 1 if "role" in reasons else 0
    return {
        "template_id": template["id"],
        "source_slide_order": template["source_slide_order"],
        "score": score,
        "reasons": reasons,
    }


def match_deck(compiled_deck: dict, template_catalog: dict):
    errors = []
    errors.extend(_validate(compiled_deck, "compiled-deck.schema.json", "compiled-deck"))
    errors.extend(_validate(template_catalog, "template-slide-catalog.schema.json", "template-catalog"))
    if errors:
        raise ValueError("template matcher input invalid: " + "; ".join(errors))

    templates_by_id = {template["id"]: template for template in template_catalog["templates"]}
    rows = []
    counts = Counter()
    for slide in compiled_deck["slides"]:
        capability = required_capability(slide)
        text_chars = slide_text_chars(slide)
        candidates = []
        for template in template_catalog["templates"]:
            candidate = _candidate(template, slide, capability, text_chars)
            if candidate:
                candidates.append(candidate)
        candidates.sort(key=lambda item: (-item["score"], item["template_id"]))

        if not candidates:
            row = {
                "slide_id": slide["slide_id"],
                "status": "semantic_fallback",
                "required_capability": capability,
                "candidates": [],
                "reasons": [
                    "No reviewed template satisfies role/expression/composition/density/capability/capacity constraints."
                ],
            }
        else:
            best_score = candidates[0]["score"]
            best = [item for item in candidates if item["score"] == best_score]
            if len(best) > 1:
                row = {
                    "slide_id": slide["slide_id"],
                    "status": "selection_required",
                    "required_capability": capability,
                    "candidates": candidates,
                    "reasons": [
                        f"{len(best)} reviewed templates tie at the highest deterministic compatibility score={best_score}."
                    ],
                }
            else:
                selected = best[0]
                source = templates_by_id[selected["template_id"]]
                row = {
                    "slide_id": slide["slide_id"],
                    "status": "clone_fill",
                    "required_capability": capability,
                    "selected_template_id": selected["template_id"],
                    "source_slide_order": source["source_slide_order"],
                    "candidates": candidates,
                    "reasons": [
                        "One reviewed template is the unique highest-scoring compatible candidate."
                    ],
                }
        rows.append(row)
        counts[row["status"]] += 1

    result = {
        "schema_version": "0.1.0",
        "deck_id": compiled_deck["deck_id"],
        "template_source": {
            "deck_path": template_catalog["source"]["deck_path"],
            "deck_sha256": template_catalog["source"]["deck_sha256"],
        },
        "slides": rows,
        "summary": {
            "clone_fill": counts["clone_fill"],
            "semantic_fallback": counts["semantic_fallback"],
            "selection_required": counts["selection_required"],
        },
    }
    schema_errors = _validate(result, "template-match-plan.schema.json", "template-match-plan")
    if schema_errors:
        raise ValueError("template match plan invalid: " + "; ".join(schema_errors))
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("compiled_deck")
    parser.add_argument("template_catalog")
    parser.add_argument("-o", "--output")
    args = parser.parse_args()
    deck = load(Path(args.compiled_deck).expanduser().resolve())
    catalog = load(Path(args.template_catalog).expanduser().resolve())
    result = match_deck(deck, catalog)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).expanduser().resolve().write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    return 2 if result["summary"]["selection_required"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
