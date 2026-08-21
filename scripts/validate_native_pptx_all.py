#!/usr/bin/env python3
from __future__ import annotations

import base64
import hashlib
import json
import subprocess
import tempfile
import zipfile
from pathlib import Path

from build_resolution_plan_v2 import build_fixture as build_resolution_plan
from compile_deck import compile_fixture
from select_expressions import ROOT
from validate_compiled_deck_promotion import _resolved_result


PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Y9Zl1sAAAAASUVORK5CYII="
)


def _materialize_asset_result(result: dict, root: Path, index: int):
    path = root / f"asset-{index}.png"
    path.write_bytes(PNG_BYTES)
    result["payload"]["path"] = str(path)
    result["payload"]["fingerprint"] = {
        "sha256": hashlib.sha256(PNG_BYTES).hexdigest(),
        "size_bytes": len(PNG_BYTES),
    }
    return result


def validate_all():
    errors = []
    fixture_dirs = sorted(
        p for p in (ROOT / "fixtures").iterdir()
        if p.is_dir() and (p / "deck-brief.json").exists()
    )
    rendered = 0
    total_slides = 0

    with tempfile.TemporaryDirectory(prefix="ppt-skills-native-all-") as tmp:
        root = Path(tmp)
        asset_index = 0
        for fixture in fixture_dirs:
            requests, diagnostics = build_resolution_plan(fixture)
            if diagnostics:
                errors.append(f"{fixture.name}: resolution plan diagnostics={diagnostics}")
                continue

            results = []
            for request in requests:
                result = _resolved_result(request)
                if request["request_type"] == "asset_binding":
                    asset_index += 1
                    result = _materialize_asset_result(result, root, asset_index)
                results.append(result)

            deck = compile_fixture(fixture, results)
            if deck["build_status"] != "render_ready":
                errors.append(
                    f"{fixture.name}: synthetic verified results did not promote to render_ready; "
                    f"status={deck['build_status']} diagnostics={deck['diagnostics']}"
                )
                continue

            compiled_path = root / f"{fixture.name}.compiled.json"
            output = root / f"{fixture.name}.pptx"
            compiled_path.write_text(
                json.dumps(deck, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            proc = subprocess.run(
                [
                    "node",
                    str(ROOT / "scripts" / "render_pptx.js"),
                    str(compiled_path),
                    str(fixture / "brand-pack.json"),
                    str(output),
                ],
                capture_output=True,
                text=True,
                timeout=90,
            )
            if proc.returncode != 0:
                errors.append(
                    f"{fixture.name}: native renderer failed: "
                    + (proc.stderr.strip() or proc.stdout.strip())
                )
                continue
            if not output.exists() or output.stat().st_size < 10000:
                errors.append(
                    f"{fixture.name}: native PPTX missing/too small size={output.stat().st_size if output.exists() else 0}"
                )
                continue

            try:
                with zipfile.ZipFile(output) as archive:
                    bad = archive.testzip()
                    if bad:
                        errors.append(f"{fixture.name}: PPTX ZIP CRC failed at {bad}")
                    slide_parts = [
                        name for name in archive.namelist()
                        if name.startswith("ppt/slides/slide") and name.endswith(".xml")
                    ]
                    if len(slide_parts) != 10:
                        errors.append(
                            f"{fixture.name}: expected 10 slide XML parts, got={len(slide_parts)}"
                        )
            except zipfile.BadZipFile as exc:
                errors.append(f"{fixture.name}: invalid PPTX ZIP: {exc}")
                continue

            rendered += 1
            total_slides += len(deck["slides"])

    return errors, {
        "fixtures": len(fixture_dirs),
        "rendered": rendered,
        "slides": total_slides,
    }


def main() -> int:
    errors, stats = validate_all()
    if errors:
        print(f"FAIL native PPTX all-fixture regression: {stats}")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"PASS native PPTX all-fixture regression: {stats}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
