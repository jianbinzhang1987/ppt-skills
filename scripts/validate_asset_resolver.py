#!/usr/bin/env python3
from __future__ import annotations

import base64
import tempfile
from pathlib import Path

from asset_resolver import resolve_request
from resolution_results import validate_result
from source_resolver import resolve_source


PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Y9Zl1sAAAAASUVORK5CYII="
)


def _request(source_ref="src.asset"):
    return {
        "schema_version": "0.1.0",
        "id": "resolve.asset.s01.asset_binding",
        "deck_id": "asset_test",
        "slide_id": "s01",
        "resolver": "asset",
        "request_type": "asset_binding",
        "source_refs": [source_ref],
        "proof_refs": ["proof.asset"],
        "required_output": {"fields": ["path", "fingerprint", "rights"]},
        "fidelity": {
            "allow_invention": False,
            "preserve_source_semantics": True,
            "preserve_values": "not_applicable",
        },
        "status": "pending",
    }


def _source(source_id, source_type, path):
    return {
        "id": source_id,
        "type": source_type,
        "title": source_id,
        "origin": {"path": path},
        "locator": {"anchor": "approved"},
        "trust": {"level": "high", "verified": True},
        "rights": {"usage": "internal", "attribution_required": False},
    }


def validate_all():
    errors = []
    passed = 0
    total = 4

    with tempfile.TemporaryDirectory(prefix="ppt-skills-asset-") as tmp:
        root = Path(tmp)
        fixture = root / "fixture"
        fixture.mkdir()

        image_path = root / "product.png"
        image_path.write_bytes(PNG_BYTES)
        source = _source("src.asset", "image", image_path.name)
        snapshot = resolve_source(fixture, source, root)

        # 1. A real resolved image Snapshot promotes to an immutable asset binding.
        request = _request()
        result = resolve_request(request, [snapshot])
        payload = result.get("payload", {})
        if (
            result.get("status") != "resolved"
            or Path(payload.get("path", "")).resolve() != image_path.resolve()
            or payload.get("fingerprint") != snapshot.get("fingerprint")
            or validate_result(request, result)
        ):
            errors.append(f"valid asset snapshot failed to resolve: {result}")
        else:
            passed += 1

        # 2. Missing Snapshot is blocked rather than trusting Registry path alone.
        request = _request()
        result = resolve_request(request, [])
        if result.get("status") != "blocked" or result.get("blockers", [{}])[0].get("code") != "SOURCE_NOT_FOUND":
            errors.append(f"missing asset snapshot was not blocked: {result}")
        else:
            passed += 1

        # 3. A resolved non-image Snapshot cannot satisfy an asset request.
        workbook_path = root / "not-image.xlsx"
        workbook_path.write_bytes(b"placeholder")
        fake_snapshot = {
            "schema_version": "0.1.0",
            "id": "snapshot.src.asset.fake",
            "source_ref": "src.asset",
            "source_type": "workbook",
            "status": "resolved",
            "path": str(workbook_path),
            "fingerprint": {"sha256": "b" * 64, "size_bytes": workbook_path.stat().st_size},
            "locator": {},
            "extraction": {"method": "manual", "payload_kind": "manual", "payload": {}},
            "trust": {"level": "high", "verified": True},
            "rights": {"usage": "internal", "attribution_required": False},
        }
        request = _request()
        result = resolve_request(request, [fake_snapshot])
        if result.get("status") != "blocked" or result.get("blockers", [{}])[0].get("code") != "SOURCE_UNREADABLE":
            errors.append(f"non-image snapshot was not blocked: {result}")
        else:
            passed += 1

        # 4. A blocked image Snapshot propagates the source failure.
        blocked_snapshot = {
            "schema_version": "0.1.0",
            "id": "snapshot.src.asset.blocked",
            "source_ref": "src.asset",
            "source_type": "image",
            "status": "blocked",
            "locator": {},
            "trust": {"level": "high", "verified": True},
            "rights": {"usage": "internal", "attribution_required": False},
            "blockers": [
                {"code": "SOURCE_NOT_FOUND", "message": "Asset file disappeared after Registry authoring."}
            ],
        }
        request = _request()
        result = resolve_request(request, [blocked_snapshot])
        if result.get("status") != "blocked" or result.get("blockers", [{}])[0].get("code") != "SOURCE_NOT_FOUND":
            errors.append(f"blocked asset snapshot did not propagate failure: {result}")
        else:
            passed += 1

    return errors, {"passed": passed, "total": total}


def main() -> int:
    errors, stats = validate_all()
    if errors:
        print(f"FAIL asset resolver: {stats['passed']}/{stats['total']}")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"PASS asset resolver: {stats['passed']}/{stats['total']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
