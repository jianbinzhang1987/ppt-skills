#!/usr/bin/env python3
from __future__ import annotations

from jsonschema import Draft202012Validator

from select_expressions import ROOT, load


RESULT_SCHEMA = load(ROOT / "schemas" / "resolution-result.schema.json")
RESULT_VALIDATOR = Draft202012Validator(RESULT_SCHEMA)


def validate_result(request: dict, result: dict) -> list[str]:
    errors: list[str] = []

    for error in sorted(RESULT_VALIDATOR.iter_errors(result), key=lambda e: list(e.absolute_path)):
        location = ".".join(str(p) for p in error.absolute_path) or "<root>"
        errors.append(f"SCHEMA {location}: {error.message}")

    identity_fields = ("deck_id", "slide_id", "resolver", "request_type")
    for field in identity_fields:
        if result.get(field) != request.get(field):
            errors.append(
                f"IDENTITY {field}: result={result.get(field)!r} request={request.get(field)!r}"
            )
    if result.get("request_id") != request.get("id"):
        errors.append("IDENTITY request_id does not match request.id")

    allowed_sources = set(request.get("source_refs", []))
    result_sources = set(result.get("source_refs", []))
    unknown_sources = result_sources - allowed_sources
    if unknown_sources:
        errors.append(f"LINEAGE result references sources outside request: {sorted(unknown_sources)}")

    allowed_proofs = set(request.get("proof_refs", []))
    result_proofs = set(result.get("proof_refs", []))
    unknown_proofs = result_proofs - allowed_proofs
    if unknown_proofs:
        errors.append(f"LINEAGE result references proofs outside request: {sorted(unknown_proofs)}")

    for lineage in result.get("lineage", []):
        if lineage.get("source_ref") not in result_sources:
            errors.append(
                f"LINEAGE source_ref={lineage.get('source_ref')} is not declared in result.source_refs"
            )

    if result.get("status") == "blocked":
        return errors

    if not result_sources and request.get("request_type") != "supporting_summary":
        errors.append("LINEAGE resolved source-bound result must cite at least one source")

    verification = result.get("verification", {})
    fidelity = request.get("fidelity", {})
    request_type = request.get("request_type")

    if fidelity.get("preserve_values") == "strict" and verification.get("values_verified") is not True:
        errors.append("FIDELITY strict preserve_values requires values_verified=true")
    if fidelity.get("required_uncertainty") and verification.get("uncertainty_preserved") is not True:
        errors.append("FIDELITY required uncertainty requires uncertainty_preserved=true")
    if request_type == "document_content" and verification.get("citations_verified") is not True:
        errors.append("FIDELITY document content requires citations_verified=true")

    payload = result.get("payload", {})
    if request_type == "document_content":
        entries = payload.get("entries", [])
        allowed_sources = set(request.get("source_refs", []))
        for i, entry in enumerate(entries):
            source_ref = entry.get("source_ref")
            if source_ref not in allowed_sources:
                errors.append(
                    f"CONTENT document entry[{i}] references source outside request: {source_ref!r}"
                )
            if entry.get("mode") in {"summary", "excerpt"} and not entry.get("text"):
                errors.append(
                    f"CONTENT document entry[{i}] mode={entry.get('mode')} requires non-empty text"
                )
        required_fields = set(request.get("required_output", {}).get("fields", []))
        if "citations" in required_fields:
            citation_sources = {entry.get("source_ref") for entry in entries if entry.get("mode") == "citation"}
            missing = allowed_sources - citation_sources
            if missing:
                errors.append(
                    f"CONTENT document result missing citation entries for source(s): {sorted(missing)}"
                )
        if "source_summaries" in required_fields:
            summary_sources = {entry.get("source_ref") for entry in entries if entry.get("mode") == "summary" and entry.get("text")}
            missing = allowed_sources - summary_sources
            if missing:
                errors.append(
                    f"CONTENT document result missing attributable summaries for source(s): {sorted(missing)}"
                )

    if request_type == "asset_binding":
        source_ref = payload.get("source_ref")
        if source_ref not in set(request.get("source_refs", [])):
            errors.append(
                f"ASSET resolved asset source_ref is outside request: {source_ref!r}"
            )
        if set(result.get("source_refs", [])) != {source_ref}:
            errors.append("ASSET result.source_refs must contain exactly the bound asset source_ref")
        fingerprint = payload.get("fingerprint", {})
        if not fingerprint.get("sha256") or fingerprint.get("size_bytes") is None:
            errors.append("ASSET resolved asset requires source fingerprint")

    if request_type == "supporting_summary":
        for i, item in enumerate(payload.get("items", [])):
            refs = set(item.get("evidence_refs", []))
            if not refs:
                errors.append(f"CONTENT supporting summary item[{i}] has no evidence refs")
            unknown = refs - allowed_proofs
            if unknown:
                errors.append(
                    f"CONTENT supporting summary item[{i}] references proof(s) outside request: {sorted(unknown)}"
                )

    if request_type == "chart_series":
        if not payload.get("series"):
            errors.append("DATA chart result requires at least one series")
        for series in payload.get("series", []):
            if not series.get("points"):
                errors.append(f"DATA chart series={series.get('id')} has no points")
            for point in series.get("points", []):
                lower, upper = point.get("lower"), point.get("upper")
                if lower is not None and upper is not None and lower > upper:
                    errors.append(
                        f"DATA chart series={series.get('id')} has interval lower>upper"
                    )

    return errors


def can_promote(request: dict, result: dict) -> tuple[bool, list[str]]:
    errors = validate_result(request, result)
    return result.get("status") == "resolved" and not errors, errors
