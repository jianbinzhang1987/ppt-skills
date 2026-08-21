#!/usr/bin/env python3
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path

from jsonschema import Draft202012Validator

from select_expressions import ROOT, load


def _schema_errors(value, schema_name: str):
    schema = load(ROOT / "schemas" / schema_name)
    return [error.message for error in Draft202012Validator(schema).iter_errors(value)]


def _present(obj: dict, path: str):
    current = obj
    for part in path.split("."):
        if not isinstance(current, dict) or part not in current:
            return False
        current = current[part]
    return True


def _get(obj: dict, path: str, default=None):
    current = obj
    for part in path.split("."):
        if not isinstance(current, dict) or part not in current:
            return default
        current = current[part]
    return current


def _reference_colors(design: dict):
    colors = {}
    observed_index = 1
    for signal in design.get("brand_signals", {}).get("colors", []):
        role = signal.get("role")
        value = signal.get("value")
        if not role or not value or signal.get("confidence") == "low":
            continue
        if role == "observed_palette":
            key = f"observed_{observed_index}"
            observed_index += 1
        else:
            key = role
        colors.setdefault(key, value)
    return colors


def _font_family(design: dict, role: str):
    typography = design.get("brand_signals", {}).get("typography", {})
    signal = typography.get(role)
    if signal and signal.get("confidence") != "low":
        return signal.get("value")
    if role == "caption":
        body = typography.get("body")
        if body and body.get("confidence") != "low":
            return body.get("value")
    return None


def _required_review_paths():
    return [
        "id",
        "family",
        "identity.name",
        "identity.logo_policy",
        "tokens.typography.display.weight",
        "tokens.typography.title.weight",
        "tokens.typography.body.weight",
        "tokens.typography.caption.weight",
        "tokens.spacing",
        "tokens.radius",
        "tokens.shadow_policy",
        "visual_grammar.composition",
        "visual_grammar.container",
        "visual_grammar.hierarchy",
        "visual_grammar.backgrounds",
        "data_visualization.charts",
        "data_visualization.tables",
        "data_visualization.diagrams",
        "imagery.photography",
        "imagery.generated_images",
        "iconography",
        "language",
    ]


def _build_typography(design: dict, review: dict, missing: list[str], accepted: list[str]):
    result = {}
    review_typography = _get(review, "tokens.typography", {}) or {}
    for role in ("display", "title", "body", "caption"):
        reviewed = review_typography.get(role, {}) or {}
        family = reviewed.get("family")
        if not family:
            family = _font_family(design, role)
            if family:
                accepted.append(f"typography.{role}")
        if not family:
            missing.append(f"tokens.typography.{role}.family")
        weight = reviewed.get("weight")
        if weight is None:
            missing.append(f"tokens.typography.{role}.weight")
        if family and weight is not None:
            token = {"family": family, "weight": weight}
            if "fallback" in reviewed:
                token["fallback"] = copy.deepcopy(reviewed["fallback"])
            result[role] = token
    mono = review_typography.get("mono")
    if mono:
        if not mono.get("family"):
            missing.append("tokens.typography.mono.family")
        elif mono.get("weight") is None:
            missing.append("tokens.typography.mono.weight")
        else:
            result["mono"] = copy.deepcopy(mono)
    return result


def build(design: dict, review: dict | None = None):
    design_errors = _schema_errors(design, "reference-design-profile.schema.json")
    if design_errors:
        raise ValueError("invalid reference design profile: " + "; ".join(design_errors))

    review = copy.deepcopy(review or {"schema_version": "0.1.0", "approve_reference_signals": False})
    review_errors = _schema_errors(review, "brand-review.schema.json")
    if review_errors:
        raise ValueError("invalid brand review: " + "; ".join(review_errors))

    source = copy.deepcopy(design["source"])
    base = {
        "schema_version": "0.1.0",
        "source": source,
        "missing_fields": [],
        "accepted_reference_signals": [],
        "review_required": True,
        "notes": [],
    }

    if review.get("approve_reference_signals") is False and len(review) > 2:
        return {
            **base,
            "status": "rejected",
            "notes": ["Reference-derived design signals were explicitly rejected. Create/select a Brand Pack from another approved source."],
        }

    if not review.get("approve_reference_signals"):
        return {
            **base,
            "status": "review_required",
            "missing_fields": _required_review_paths(),
            "notes": ["Reference signals have not been explicitly approved. No Brand Pack candidate was generated."],
        }

    missing = [path for path in _required_review_paths() if not _present(review, path)]
    accepted: list[str] = []

    colors = _reference_colors(design)
    overrides = _get(review, "tokens.color_overrides", {}) or {}
    overridden_keys = set(overrides)
    colors.update(overrides)
    for key in sorted(set(colors) - overridden_keys):
        accepted.append(f"colors.{key}")
    for required_role in ("brand_primary", "text_primary", "surface"):
        if required_role not in colors:
            missing.append(f"tokens.color_overrides.{required_role}")
    if len(colors) < 3:
        missing.append("tokens.color_overrides")

    typography = _build_typography(design, review, missing, accepted)

    whitespace_override = _get(review, "visual_grammar.whitespace_override")
    whitespace_signal = _get(design, "brand_signals.whitespace", {}) or {}
    if whitespace_override:
        whitespace = whitespace_override
    elif whitespace_signal.get("confidence") != "low" and whitespace_signal.get("value"):
        whitespace = whitespace_signal["value"]
        accepted.append("visual_grammar.whitespace")
    else:
        whitespace = None
        missing.append("visual_grammar.whitespace_override")

    noise_override = _get(review, "visual_grammar.visual_noise_override")
    noise_signal = _get(design, "brand_signals.visual_noise", {}) or {}
    if noise_override:
        visual_noise = noise_override
    elif noise_signal.get("confidence") != "low" and noise_signal.get("value"):
        visual_noise = noise_signal["value"]
        accepted.append("visual_grammar.visual_noise")
    else:
        visual_noise = None
        missing.append("visual_grammar.visual_noise_override")

    missing = sorted(set(missing))
    if missing:
        result = {
            **base,
            "status": "review_required",
            "missing_fields": missing,
            "accepted_reference_signals": sorted(set(accepted)),
            "notes": ["Brand Review is incomplete. Missing fields must be resolved explicitly; defaults were not invented."],
        }
        wrapper_errors = _schema_errors(result, "brand-pack-draft-result.schema.json")
        if wrapper_errors:
            raise ValueError("invalid brand-pack draft result: " + "; ".join(wrapper_errors))
        return result

    candidate = {
        "schema_version": "0.1.0",
        "id": review["id"],
        "family": review["family"],
        "identity": copy.deepcopy(review["identity"]),
        "tokens": {
            "colors": colors,
            "typography": typography,
            "spacing": copy.deepcopy(review["tokens"]["spacing"]),
            "radius": copy.deepcopy(review["tokens"]["radius"]),
            "shadow_policy": review["tokens"]["shadow_policy"],
        },
        "visual_grammar": {
            "composition": copy.deepcopy(review["visual_grammar"]["composition"]),
            "whitespace": whitespace,
            "visual_noise": visual_noise,
            "container": copy.deepcopy(review["visual_grammar"]["container"]),
            "hierarchy": copy.deepcopy(review["visual_grammar"]["hierarchy"]),
            "backgrounds": copy.deepcopy(review["visual_grammar"]["backgrounds"]),
        },
        "data_visualization": copy.deepcopy(review["data_visualization"]),
        "imagery": copy.deepcopy(review["imagery"]),
        "iconography": copy.deepcopy(review["iconography"]),
        "language": copy.deepcopy(review["language"]),
    }
    candidate_errors = _schema_errors(candidate, "brand-pack.schema.json")
    if candidate_errors:
        raise ValueError("reviewed Brand Pack candidate failed schema: " + "; ".join(candidate_errors))

    result = {
        **base,
        "status": "candidate_ready",
        "missing_fields": [],
        "accepted_reference_signals": sorted(set(accepted)),
        "review_required": False,
        "candidate": candidate,
        "notes": ["Candidate combines explicitly approved reference signals with reviewed brand decisions. Review overrides take precedence."],
    }
    wrapper_errors = _schema_errors(result, "brand-pack-draft-result.schema.json")
    if wrapper_errors:
        raise ValueError("invalid brand-pack draft result: " + "; ".join(wrapper_errors))
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("reference_design_profile")
    parser.add_argument("--review")
    parser.add_argument("-o", "--output")
    args = parser.parse_args()
    design = load(Path(args.reference_design_profile))
    review = load(Path(args.review)) if args.review else None
    result = build(design, review)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
    else:
        print(text)
    return 0 if result["status"] == "candidate_ready" else 2 if result["status"] == "review_required" else 3


if __name__ == "__main__":
    raise SystemExit(main())
