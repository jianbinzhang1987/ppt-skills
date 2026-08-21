#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from jsonschema import Draft202012Validator

from select_expressions import ROOT, load


def _norm(value: str | None):
    return value.strip().casefold() if value else None


def _candidate(entry: dict, reasons: list[str]):
    return {
        "id": entry["id"],
        "family": entry["family"],
        "score": float(len(reasons)),
        "reasons": reasons,
    }


def resolve(*, pack_ref=None, family=None, use_case=None, delivery_mode=None, tags=None, include_experimental=False):
    catalog = load(ROOT / "catalog" / "brand-pack-catalog.json")
    entries = [entry for entry in catalog["entries"] if entry["status"] == "active" or (include_experimental and entry["status"] == "experimental")]
    query = {
        **({"pack_ref": pack_ref} if pack_ref else {}),
        **({"family": family} if family else {}),
        **({"use_case": use_case} if use_case else {}),
        **({"delivery_mode": delivery_mode} if delivery_mode else {}),
        **({"tags": list(tags)} if tags else {}),
    }

    if pack_ref:
        needle = _norm(pack_ref)
        matched = []
        for entry in entries:
            if _norm(entry["id"]) == needle:
                matched.append((entry, ["exact_id"]))
            elif needle in {_norm(alias) for alias in entry.get("aliases", [])}:
                matched.append((entry, ["exact_alias"]))
        if not matched:
            result = {"schema_version": "0.1.0", "status": "not_found", "query": query, "candidates": [], "notes": ["No active Brand Pack matched the explicit pack_ref/id/alias."]}
            return _validate(result)
        return _finish(query, matched)

    filtered = []
    family_norm = _norm(family)
    use_norm = _norm(use_case)
    delivery_norm = _norm(delivery_mode)
    tag_norms = {_norm(tag) for tag in (tags or [])}
    for entry in entries:
        reasons = []
        if family:
            if _norm(entry["family"]) != family_norm:
                continue
            reasons.append("family")
        if use_case:
            if use_norm not in {_norm(value) for value in entry.get("use_cases", [])}:
                continue
            reasons.append("use_case")
        if delivery_mode:
            if delivery_norm not in {_norm(value) for value in entry.get("delivery_modes", [])}:
                continue
            reasons.append("delivery_mode")
        if tag_norms:
            entry_tags = {_norm(value) for value in entry.get("tags", [])}
            if not tag_norms.issubset(entry_tags):
                continue
            reasons.extend(f"tag:{tag}" for tag in sorted(tag_norms))
        filtered.append((entry, reasons or ["active_catalog_entry"]))

    if not filtered:
        result = {"schema_version": "0.1.0", "status": "not_found", "query": query, "candidates": [], "notes": ["No active Brand Pack satisfies all hard selection constraints."]}
        return _validate(result)
    return _finish(query, filtered)


def _finish(query: dict, matched):
    candidates = [_candidate(entry, reasons) for entry, reasons in matched]
    candidates.sort(key=lambda item: item["id"])
    if len(matched) != 1:
        return _validate({
            "schema_version": "0.1.0",
            "status": "selection_required",
            "query": query,
            "candidates": candidates,
            "notes": ["Multiple active Brand Packs satisfy the hard constraints. Upstream intent/brand selection must choose one explicitly."],
        })
    entry, _ = matched[0]
    pack = load(ROOT / entry["pack_path"])
    return _validate({
        "schema_version": "0.1.0",
        "status": "resolved",
        "query": query,
        "candidates": candidates,
        "selected": {"id": entry["id"], "family": entry["family"], "pack_path": entry["pack_path"], "pack": pack},
        "notes": ["Brand Pack was resolved deterministically from the active catalog. Deck Lock should store the exact selected pack id/version."],
    })


def _validate(result: dict):
    schema = load(ROOT / "schemas" / "brand-pack-selection.schema.json")
    errors = [error.message for error in Draft202012Validator(schema).iter_errors(result)]
    if errors:
        raise ValueError("brand selection result schema invalid: " + "; ".join(errors))
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pack-ref")
    parser.add_argument("--family")
    parser.add_argument("--use-case")
    parser.add_argument("--delivery-mode")
    parser.add_argument("--tag", action="append", default=[])
    parser.add_argument("--include-experimental", action="store_true")
    parser.add_argument("-o", "--output")
    args = parser.parse_args()
    result = resolve(
        pack_ref=args.pack_ref,
        family=args.family,
        use_case=args.use_case,
        delivery_mode=args.delivery_mode,
        tags=args.tag,
        include_experimental=args.include_experimental,
    )
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
    else:
        print(text)
    return 0 if result["status"] == "resolved" else 2 if result["status"] == "selection_required" else 3


if __name__ == "__main__":
    raise SystemExit(main())
