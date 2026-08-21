#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from jsonschema import Draft202012Validator

from resolution_results import validate_result
from select_expressions import ROOT, load


MAPPING_VALIDATOR = Draft202012Validator(load(ROOT / "schemas" / "data-mapping.schema.json"))
CELL_RE = re.compile(r"^([A-Z]+)([1-9][0-9]*)$")


def _blocked(request: dict, code: str, message: str, *, source_ref: str | None = None):
    blocker = {"code": code, "message": message}
    if source_ref:
        blocker["source_ref"] = source_ref
    return {
        "schema_version": "0.1.0",
        "id": f"result.{request['deck_id']}.{request['slide_id']}.{request['request_type']}",
        "request_id": request["id"],
        "deck_id": request["deck_id"],
        "slide_id": request["slide_id"],
        "resolver": "data",
        "request_type": request["request_type"],
        "status": "blocked",
        "source_refs": [source_ref] if source_ref else list(request.get("source_refs", [])),
        "proof_refs": list(request.get("proof_refs", [])),
        "verification": {
            "source_refs_match": True,
            "no_invention": True,
            "source_semantics_preserved": True,
        },
        "blockers": [blocker],
    }


def _cell_lookup(snapshot: dict):
    payload = snapshot.get("extraction", {}).get("payload", {})
    rows = payload.get("rows", [])
    lookup = {}
    for row in rows:
        for cell in row:
            address = cell.get("address")
            if address:
                lookup[address.upper()] = cell
    return lookup


def _number(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _verify_mapping(request: dict, mapping: dict, snapshot: dict):
    errors = [error.message for error in MAPPING_VALIDATOR.iter_errors(mapping)]
    if errors:
        return "MANUAL_REVIEW_REQUIRED", "Data mapping schema invalid: " + "; ".join(errors)
    if mapping["request_id"] != request["id"]:
        return "MANUAL_REVIEW_REQUIRED", "Mapping request_id does not match Resolution Request."
    if mapping["source_ref"] not in request.get("source_refs", []):
        return "MANUAL_REVIEW_REQUIRED", "Mapping source_ref is outside Resolution Request source_refs."
    if snapshot.get("source_ref") != mapping["source_ref"]:
        return "MANUAL_REVIEW_REQUIRED", "Snapshot source_ref does not match mapping source_ref."
    if snapshot.get("status") != "resolved":
        blocker = snapshot.get("blockers", [{}])[0]
        code = blocker.get("code", "SOURCE_UNREADABLE")
        mapped = {
            "SOURCE_NOT_FOUND": "SOURCE_NOT_FOUND",
            "LOCATOR_NOT_FOUND": "LOCATOR_NOT_FOUND",
            "SOURCE_UNREADABLE": "SOURCE_UNREADABLE",
            "UNSUPPORTED_SOURCE_TYPE": "SOURCE_UNREADABLE",
            "MANUAL_REVIEW_REQUIRED": "MANUAL_REVIEW_REQUIRED",
        }.get(code, "SOURCE_UNREADABLE")
        return mapped, blocker.get("message", "Source snapshot is blocked.")
    if snapshot.get("id") != mapping["snapshot_id"]:
        return "MANUAL_REVIEW_REQUIRED", "Snapshot ID does not match mapping snapshot_id."
    actual_hash = snapshot.get("fingerprint", {}).get("sha256")
    if actual_hash != mapping["snapshot_sha256"]:
        return "MANUAL_REVIEW_REQUIRED", "Snapshot fingerprint changed since the mapping was authored."
    extraction = snapshot.get("extraction", {})
    if extraction.get("payload_kind") != "table":
        return "SOURCE_UNREADABLE", "Data Resolver requires a table Source Snapshot."
    return None, None


def _locator_string(snapshot: dict, addresses: list[str]):
    payload = snapshot.get("extraction", {}).get("payload", {})
    sheet = payload.get("sheet", "")
    unique = list(dict.fromkeys(addresses))
    return f"sheet:{sheet} cells:{','.join(unique)}"


def _resolve_metric(request: dict, mapping: dict, snapshot: dict):
    lookup = _cell_lookup(snapshot)
    spec = mapping["metric"]
    address = spec["value_cell"].upper()
    cell = lookup.get(address)
    if not cell:
        return _blocked(request, "LOCATOR_NOT_FOUND", f"Mapped metric value cell not present in snapshot: {address}", source_ref=mapping["source_ref"])
    value = _number(cell.get("value"))
    if value is None:
        detail = "formula has no cached numeric value" if cell.get("formula") else f"value={cell.get('value')!r} is not numeric"
        return _blocked(request, "AMBIGUOUS_VALUE", f"Metric cell {address} cannot be promoted: {detail}.", source_ref=mapping["source_ref"])

    addresses = [address]
    payload = {"value": value}
    if spec.get("unit") is not None:
        payload["unit"] = spec["unit"]
    elif spec.get("unit_cell"):
        unit_address = spec["unit_cell"].upper()
        unit_cell = lookup.get(unit_address)
        if not unit_cell or unit_cell.get("value") is None:
            return _blocked(request, "LOCATOR_NOT_FOUND", f"Mapped metric unit cell unavailable: {unit_address}", source_ref=mapping["source_ref"])
        payload["unit"] = str(unit_cell["value"])
        addresses.append(unit_address)
    if spec.get("label"):
        payload["label"] = spec["label"]
    elif spec.get("label_cell"):
        label_address = spec["label_cell"].upper()
        label_cell = lookup.get(label_address)
        if not label_cell or label_cell.get("value") is None:
            return _blocked(request, "LOCATOR_NOT_FOUND", f"Mapped metric label cell unavailable: {label_address}", source_ref=mapping["source_ref"])
        payload["label"] = str(label_cell["value"])
        addresses.append(label_address)

    benchmark_address = spec.get("benchmark_value_cell")
    if benchmark_address:
        benchmark_address = benchmark_address.upper()
        benchmark_cell = lookup.get(benchmark_address)
        benchmark_value = _number(benchmark_cell.get("value")) if benchmark_cell else None
        if benchmark_value is None:
            return _blocked(request, "AMBIGUOUS_VALUE", f"Mapped benchmark cell is unavailable or non-numeric: {benchmark_address}", source_ref=mapping["source_ref"])
        payload["benchmark"] = {"value": benchmark_value}
        if spec.get("benchmark_label"):
            payload["benchmark"]["label"] = spec["benchmark_label"]
        addresses.append(benchmark_address)

    return {
        "schema_version": "0.1.0",
        "id": f"result.{request['deck_id']}.{request['slide_id']}.metric_value",
        "request_id": request["id"],
        "deck_id": request["deck_id"],
        "slide_id": request["slide_id"],
        "resolver": "data",
        "request_type": "metric_value",
        "status": "resolved",
        "source_refs": [mapping["source_ref"]],
        "proof_refs": list(request.get("proof_refs", [])),
        "payload": payload,
        "lineage": [{
            "source_ref": mapping["source_ref"],
            "locator": _locator_string(snapshot, addresses),
            "method": "table_extract",
            "notes": "Value was selected by an explicit Data Mapping Contract; no header/series inference was performed.",
        }],
        "verification": {
            "source_refs_match": True,
            "no_invention": True,
            "source_semantics_preserved": True,
            "values_verified": True,
        },
    }


def _resolve_chart(request: dict, mapping: dict, snapshot: dict):
    lookup = _cell_lookup(snapshot)
    spec = mapping["chart"]
    start, end = spec["data_start_row"], spec["data_end_row"]
    if end < start:
        return _blocked(request, "MANUAL_REVIEW_REQUIRED", "chart.data_end_row is before data_start_row.", source_ref=mapping["source_ref"])

    series_payload = []
    used_addresses = []
    uncertainty_modes = []
    for series in spec["series"]:
        points = []
        has_bounds = bool(series.get("lower_column") and series.get("upper_column"))
        uncertainty_modes.append(has_bounds)
        for row in range(start, end + 1):
            x_address = f"{spec['category_column'].upper()}{row}"
            y_address = f"{series['value_column'].upper()}{row}"
            x_cell, y_cell = lookup.get(x_address), lookup.get(y_address)
            if not x_cell or x_cell.get("value") is None:
                return _blocked(request, "LOCATOR_NOT_FOUND", f"Chart category cell unavailable: {x_address}", source_ref=mapping["source_ref"])
            y = _number(y_cell.get("value")) if y_cell else None
            if y is None:
                return _blocked(request, "AMBIGUOUS_VALUE", f"Chart value cell is unavailable or non-numeric: {y_address}", source_ref=mapping["source_ref"])
            point = {"x": x_cell["value"], "y": y}
            used_addresses.extend([x_address, y_address])

            if has_bounds:
                lower_address = f"{series['lower_column'].upper()}{row}"
                upper_address = f"{series['upper_column'].upper()}{row}"
                lower_cell, upper_cell = lookup.get(lower_address), lookup.get(upper_address)
                lower = _number(lower_cell.get("value")) if lower_cell else None
                upper = _number(upper_cell.get("value")) if upper_cell else None
                if lower is None or upper is None:
                    return _blocked(request, "AMBIGUOUS_VALUE", f"Chart interval cells unavailable/non-numeric: {lower_address}/{upper_address}", source_ref=mapping["source_ref"])
                if lower > upper:
                    return _blocked(request, "AMBIGUOUS_VALUE", f"Chart interval lower>upper at row {row}.", source_ref=mapping["source_ref"])
                point["lower"] = lower
                point["upper"] = upper
                used_addresses.extend([lower_address, upper_address])
            points.append(point)

        item = {
            "id": series["id"],
            "label": series["label"],
            "points": points,
        }
        if series.get("role"):
            item["role"] = series["role"]
        series_payload.append(item)

    required_uncertainty = bool(request.get("fidelity", {}).get("required_uncertainty"))
    scenario_roles = {str(series.get("role", "")).lower() for series in spec["series"]}
    scenario_uncertainty = len(series_payload) >= 2 and bool(scenario_roles & {"downside", "base", "upside", "scenario"})
    bounds_uncertainty = bool(uncertainty_modes) and all(uncertainty_modes)
    uncertainty_preserved = bounds_uncertainty or scenario_uncertainty
    if required_uncertainty and not uncertainty_preserved:
        return _blocked(
            request,
            "INSUFFICIENT_EVIDENCE",
            "Resolution Request requires uncertainty, but mapping provides neither interval columns nor explicit scenario series roles.",
            source_ref=mapping["source_ref"],
        )

    result = {
        "schema_version": "0.1.0",
        "id": f"result.{request['deck_id']}.{request['slide_id']}.chart_series",
        "request_id": request["id"],
        "deck_id": request["deck_id"],
        "slide_id": request["slide_id"],
        "resolver": "data",
        "request_type": "chart_series",
        "status": "resolved",
        "source_refs": [mapping["source_ref"]],
        "proof_refs": list(request.get("proof_refs", [])),
        "payload": {"series": series_payload},
        "lineage": [{
            "source_ref": mapping["source_ref"],
            "locator": _locator_string(snapshot, used_addresses),
            "method": "table_extract",
            "notes": "Category/series/interval columns were selected by an explicit Data Mapping Contract; no column-role inference was performed.",
        }],
        "verification": {
            "source_refs_match": True,
            "no_invention": True,
            "source_semantics_preserved": True,
            "values_verified": True,
            "uncertainty_preserved": uncertainty_preserved if required_uncertainty else True,
        },
    }
    return result


def resolve_request(request: dict, mapping: dict, snapshot: dict):
    if request.get("resolver") != "data" or request.get("request_type") not in {"chart_series", "metric_value"}:
        return _blocked(request, "MANUAL_REVIEW_REQUIRED", "Data Resolver only supports chart_series and metric_value requests.")

    code, message = _verify_mapping(request, mapping, snapshot)
    if code:
        result = _blocked(request, code, message, source_ref=mapping.get("source_ref"))
    elif request["request_type"] == "metric_value" and mapping["mapping_type"] == "metric_cell":
        result = _resolve_metric(request, mapping, snapshot)
    elif request["request_type"] == "chart_series" and mapping["mapping_type"] == "chart_table":
        result = _resolve_chart(request, mapping, snapshot)
    else:
        result = _blocked(request, "MANUAL_REVIEW_REQUIRED", "Mapping type does not match Resolution Request type.", source_ref=mapping.get("source_ref"))

    gate_errors = validate_result(request, result)
    if gate_errors:
        return _blocked(
            request,
            "MANUAL_REVIEW_REQUIRED",
            "Generated Resolution Result failed Promotion Gate validation: " + "; ".join(gate_errors),
            source_ref=mapping.get("source_ref"),
        )
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("request")
    parser.add_argument("mapping")
    parser.add_argument("snapshot")
    args = parser.parse_args()
    request = load(Path(args.request))
    mapping = load(Path(args.mapping))
    snapshot = load(Path(args.snapshot))
    print(json.dumps(resolve_request(request, mapping, snapshot), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
