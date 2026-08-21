#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from build_resolution_plan import _proof_closure_ids, _request
from compile_assets import compile_fixture as compile_assets
from compile_charts import compile_fixture as compile_charts
from compile_documents import compile_fixture as compile_documents
from compile_messages import compile_fixture as compile_messages
from compile_metrics import compile_fixture as compile_metrics
from render_readiness import readiness_for_fixture
from select_expressions import ROOT, load


def build_fixture(fixture: Path):
    deck = load(fixture / "deck-brief.json")
    deck_id = deck["deck_id"]
    proofs_by_id = {proof["id"]: proof for proof in load(fixture / "proofs.json")}

    readiness_rows, readiness_diagnostics = readiness_for_fixture(fixture)
    diagnostics = [diagnostic for _, diagnostic in readiness_diagnostics]

    charts = {contract["slide_id"]: contract for contract in compile_charts(fixture)[0]}
    metrics = {contract["slide_id"]: contract for contract in compile_metrics(fixture)[0]}
    documents = {contract["slide_id"]: contract for contract in compile_documents(fixture)[0]}
    messages = {contract["slide_id"]: contract for contract in compile_messages(fixture)[0]}
    assets = {contract["slide_id"]: contract for contract in compile_assets(fixture)[0]}

    requests = []
    for row in readiness_rows:
        sid = row["slide_id"]
        status = row["status"]
        if status == "contract_ready":
            continue

        if status == "data_resolution_required":
            if sid in charts:
                contract = charts[sid]
                binding = contract["data_binding"]
                fidelity = contract.get("fidelity", {})
                uncertainty = contract.get("uncertainty", {})
                request = _request(
                    deck_id,
                    sid,
                    "data",
                    "chart_series",
                    binding.get("source_refs", []),
                    [binding["proof_ref"]],
                    ["series"],
                    contract.get("chart_kind", "chart"),
                    notes=[
                        "Resolve concrete x/y series from cited sources only; do not infer missing series or values.",
                        "Column/series semantics require an explicit Data Mapping Contract before resolution.",
                    ],
                    fidelity={
                        "preserve_values": fidelity.get("preserve_values", "strict"),
                        "required_uncertainty": bool(uncertainty.get("required", False)),
                    },
                )
                requests.append(request)
                continue

            if sid in metrics:
                contract = metrics[sid]
                binding = contract["data_binding"]
                fidelity = contract.get("fidelity", {})
                request = _request(
                    deck_id,
                    sid,
                    "data",
                    "metric_value",
                    binding.get("source_refs", []),
                    [binding["proof_ref"]],
                    ["value"],
                    contract.get("metric_kind", "metric"),
                    notes=[
                        "Resolve the hero value from an explicit cell/value mapping; do not synthesize a headline number."
                    ],
                    fidelity={
                        "preserve_values": fidelity.get("preserve_values", "strict"),
                    },
                )
                requests.append(request)
                continue

            diagnostics.append(
                {
                    "code": "INVALID_REFERENCE",
                    "severity": "error",
                    "owner": "qa",
                    "message": f"Slide={sid} requires data resolution but no chart/metric contract owns it.",
                }
            )
            continue

        if status == "source_resolution_required":
            if sid in assets:
                contract = assets[sid]
                binding = contract["asset_binding"]
                proof_refs = list(
                    dict.fromkeys(
                        [contract.get("semantic_proof_ref"), contract.get("asset_proof_ref")]
                    )
                )
                proof_refs = [proof_ref for proof_ref in proof_refs if proof_ref]
                request = _request(
                    deck_id,
                    sid,
                    "asset",
                    "asset_binding",
                    [binding["source_ref"]],
                    proof_refs,
                    ["path", "fingerprint", "rights"],
                    contract.get("asset_kind", "image"),
                    notes=[
                        "Resolve the exact visual asset file and fingerprint from Source Snapshot.",
                        "Registry path alone is not render-ready and generated replacement is forbidden.",
                    ],
                    fidelity={
                        "preserve_values": contract.get("fidelity", {}).get(
                            "preserve_values", "not_applicable"
                        )
                    },
                )
                requests.append(request)
                continue

            if sid in documents:
                contract = documents[sid]
                binding = contract["data_binding"]
                document_kind = contract.get("document_kind", "document")
                fields = ["citations"]
                if document_kind == "literature_gap":
                    fields = ["source_summaries", "citations"]
                request = _request(
                    deck_id,
                    sid,
                    "document",
                    "document_content",
                    binding.get("source_refs", []),
                    [binding["proof_ref"]],
                    fields,
                    document_kind,
                    notes=[
                        "Resolve document text/citations from Source Snapshots. Summary prose requires an independently reviewed Content Draft."
                    ],
                )
                requests.append(request)
                continue

            diagnostics.append(
                {
                    "code": "INVALID_REFERENCE",
                    "severity": "error",
                    "owner": "qa",
                    "message": f"Slide={sid} requires source resolution but no asset/document contract owns it.",
                }
            )
            continue

        if status == "content_resolution_required":
            contract = messages.get(sid)
            if not contract:
                diagnostics.append(
                    {
                        "code": "INVALID_REFERENCE",
                        "severity": "error",
                        "owner": "qa",
                        "message": f"Slide={sid} requires content resolution but no message contract owns it.",
                    }
                )
                continue
            content = contract.get("content", {})
            top_proof_refs = content.get("evidence_refs", [])
            proof_refs = _proof_closure_ids(proofs_by_id, top_proof_refs)
            source_refs = content.get("source_refs", [])
            request = _request(
                deck_id,
                sid,
                "content",
                "supporting_summary",
                source_refs,
                proof_refs,
                ["supporting_summary"],
                contract.get("message_kind", "message"),
                notes=[
                    "Generate support only after resolving cited evidence; preserve the existing claim exactly.",
                    "Every summary item should cite the most specific supporting proof(s), not only the synthesis proof.",
                ],
            )
            requests.append(request)
            continue

        diagnostics.append(
            {
                "code": "INVALID_REFERENCE",
                "severity": "error",
                "owner": "qa",
                "message": f"Unknown readiness status={status!r} for slide={sid}.",
            }
        )

    return requests, diagnostics


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("fixture", nargs="?", default="fixtures/ceo-strategy")
    args = parser.parse_args()
    fixture = Path(args.fixture)
    if not fixture.is_absolute():
        fixture = ROOT / fixture
    requests, diagnostics = build_fixture(fixture)
    if diagnostics:
        print(json.dumps({"requests": requests, "diagnostics": diagnostics}, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps(requests, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
