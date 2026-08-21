#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path

from evaluate_selector import evaluate_fixture
from evaluate_selector_cases import evaluate_cases
from validate_assets import validate_all as validate_all_assets
from validate_asset_resolver import validate_all as validate_asset_resolver
from validate_catalog import validate_catalog
from validate_charts import validate_all_charts
from validate_compiled_decks import validate_all as validate_all_compiled_decks
from validate_data_resolver import validate_all as validate_data_resolver
from validate_diagrams import validate_all as validate_all_diagrams
from validate_document_resolver import validate_all as validate_document_resolver
from validate_documents import validate_all as validate_all_documents
from validate_fixture import ROOT, validate_fixture
from validate_frameworks import validate_all as validate_all_frameworks
from validate_matrices import validate_all as validate_all_matrices
from validate_messages import validate_all as validate_all_messages
from validate_metrics import validate_all as validate_all_metrics
from validate_region_layouts import validate_compiled_contracts, validate_layout_catalog
from validate_timelines import validate_all as validate_all_timelines
from validate_textual_compilers import validate_all as validate_all_textual
from render_readiness import summarize_all as summarize_render_readiness
from validate_resolution_plan import validate_all as validate_resolution_plan
from validate_resolution_results import validate_cases as validate_resolution_result_cases
from validate_source_resolver import validate_all as validate_source_resolver
from validate_content_budget import validate_all as validate_content_budget
from validate_compiled_decks import validate_all as validate_compiled_decks
from validate_deck_lock_compiler import validate_all as validate_deck_lock_compiler
from validate_design_policies import validate_all as validate_design_policies
from validate_project_design import validate_all as validate_project_design


def pct(n, d):
    return 0.0 if not d else 100.0 * n / d


def main() -> int:
    failed = False

    catalog_errors = validate_catalog()
    if catalog_errors:
        failed = True
        print('FAIL catalog')
        for error in catalog_errors:
            print(f'- {error}')
    else:
        print('PASS catalog')

    policy_errors, policy_stats = validate_design_policies()
    if policy_errors:
        failed = True
        print('FAIL design policies')
        for error in policy_errors:
            print(f'- {error}')
    else:
        print(f"PASS design policies: {policy_stats}")

    project_design_errors, project_design_stats = validate_project_design()
    if project_design_errors:
        failed = True
        print('FAIL project design resolver')
        for error in project_design_errors:
            print(f'- {error}')
    else:
        print(f"PASS project design resolver: {project_design_stats}")

    lock_errors, lock_stats = validate_deck_lock_compiler()
    if lock_errors:
        failed = True
        print('FAIL Deck Lock Compiler')
        for error in lock_errors:
            print(f'- {error}')
    else:
        print(f"PASS Deck Lock Compiler: {lock_stats}")

    fixtures = sorted(p for p in (ROOT / 'fixtures').iterdir() if p.is_dir() and (p / 'deck-brief.json').exists())
    for fixture in fixtures:
        errors, stats = validate_fixture(fixture)
        if errors:
            failed = True
            print(f'FAIL fixture {fixture.name}')
            for error in errors:
                print(f'- {error}')
        else:
            print(f"PASS fixture {fixture.name}: slides={stats['slides']} proofs={stats['proofs']} sources={stats['sources']}")

    layout_catalog_errors = validate_layout_catalog()
    compiled_layout_errors, layout_stats = validate_compiled_contracts()
    if layout_catalog_errors or compiled_layout_errors:
        failed = True
        print('FAIL region layout system')
        for error in layout_catalog_errors + compiled_layout_errors:
            print(f'- {error}')
    else:
        print(
            f"PASS region layout system: fixtures={layout_stats['fixtures']} "
            f"slides={layout_stats['slides']} archetypes_used={len(layout_stats['archetypes'])}"
        )

    chart_errors, chart_stats = validate_all_charts()
    if chart_errors:
        failed = True
        print('FAIL chart compiler')
        for error in chart_errors:
            print(f'- {error}')
    else:
        print(
            f"PASS chart compiler: charts={chart_stats['charts']} "
            f"kinds={','.join(sorted(chart_stats['kinds']))}"
        )

    diagram_errors, diagram_stats = validate_all_diagrams()
    if diagram_errors:
        failed = True
        print('FAIL diagram compiler')
        for error in diagram_errors:
            print(f'- {error}')
    else:
        print(
            f"PASS diagram compiler: diagrams={diagram_stats['diagrams']} "
            f"kinds={','.join(diagram_stats['kinds'])} "
            f"strategies={','.join(diagram_stats['strategies'])}"
        )

    timeline_errors, timeline_stats = validate_all_timelines()
    if timeline_errors:
        failed = True
        print('FAIL timeline compiler')
        for error in timeline_errors:
            print(f'- {error}')
    else:
        print(
            f"PASS timeline compiler: timelines={timeline_stats['timelines']} "
            f"kinds={','.join(timeline_stats['kinds'])}"
        )

    matrix_errors, matrix_stats = validate_all_matrices()
    if matrix_errors:
        failed = True
        print('FAIL matrix compiler')
        for error in matrix_errors:
            print(f'- {error}')
    else:
        print(
            f"PASS matrix compiler: matrices={matrix_stats['matrices']} "
            f"kinds={','.join(matrix_stats['kinds'])} "
            f"strategies={','.join(matrix_stats['strategies'])}"
        )

    asset_errors, asset_stats = validate_all_assets()
    if asset_errors:
        failed = True
        print('FAIL asset compiler')
        for error in asset_errors:
            print(f'- {error}')
    else:
        print(
            f"PASS asset compiler: assets={asset_stats['assets']} "
            f"kinds={','.join(asset_stats['kinds'])}"
        )

    metric_errors, metric_stats = validate_all_metrics()
    if metric_errors:
        failed = True
        print('FAIL metric compiler')
        for error in metric_errors:
            print(f'- {error}')
    else:
        print(
            f"PASS metric compiler: metrics={metric_stats['metrics']} "
            f"resolved={metric_stats['resolved']} semantic_only={metric_stats['semantic_only']}"
        )

    message_errors, message_stats = validate_all_messages()
    if message_errors:
        failed = True
        print('FAIL message compiler')
        for error in message_errors:
            print(f'- {error}')
    else:
        print(
            f"PASS message compiler: messages={message_stats['messages']} "
            f"resolved={message_stats['resolved']} semantic_only={message_stats['semantic_only']} "
            f"kinds={','.join(message_stats['kinds'])}"
        )

    textual_errors, textual_stats = validate_all_textual()
    if textual_errors:
        failed = True
        print('FAIL textual compilers')
        for error in textual_errors:
            print(f'- {error}')
    else:
        print(
            f"PASS textual compilers: messages={textual_stats['messages']} "
            f"frameworks={textual_stats['frameworks']} documents={textual_stats['documents']}"
        )

    readiness_rows, readiness_diagnostics, readiness_statuses, _, _ = summarize_render_readiness()
    if readiness_diagnostics or readiness_statuses.get('compiler_missing') or readiness_statuses.get('selection_error'):
        failed = True
        print('FAIL render readiness')
        for fixture_name, compiler_name, diagnostic in readiness_diagnostics:
            print(f"- {fixture_name}/{compiler_name}: {diagnostic['code']} {diagnostic['message']}")
    else:
        parts = []
        for key in ('contract_ready','data_resolution_required','source_resolution_required','content_resolution_required'):
            if readiness_statuses.get(key):
                parts.append(f"{key}={readiness_statuses[key]}")
        print('PASS render readiness: ' + ' '.join(parts))

    framework_errors, framework_stats = validate_all_frameworks()
    if framework_errors:
        failed = True
        print('FAIL framework compiler')
        for error in framework_errors:
            print(f'- {error}')
    else:
        print(
            f"PASS framework compiler: frameworks={framework_stats['frameworks']} "
            f"kinds={','.join(framework_stats['kinds'])}"
        )

    document_errors, document_stats = validate_all_documents()
    if document_errors:
        failed = True
        print('FAIL document compiler')
        for error in document_errors:
            print(f'- {error}')
    else:
        print(
            f"PASS document compiler: documents={document_stats['documents']} "
            f"kinds={','.join(document_stats['kinds'])}"
        )

    resolution_errors, resolution_stats = validate_resolution_plan()
    if resolution_errors:
        failed = True
        print('FAIL resolution plan')
        for error in resolution_errors:
            print(f'- {error}')
    else:
        print(f"PASS resolution plan: requests={resolution_stats['requests']} types={resolution_stats['request_types']}")

    budget_errors, budget_stats = validate_content_budget()
    if budget_errors:
        failed = True
        print('FAIL content budget')
        for error in budget_errors:
            print(f'- {error}')
    else:
        print(f"PASS content budget: {budget_stats}")

    compiled_errors, compiled_stats = validate_compiled_decks()
    if compiled_errors:
        failed = True
        print('FAIL compiled decks')
        for error in compiled_errors:
            print(f'- {error}')
    else:
        print(f"PASS compiled decks: {compiled_stats}")

    asset_resolver_errors, asset_resolver_stats = validate_asset_resolver()
    if asset_resolver_errors:
        failed = True
        print(f"FAIL asset resolver: {asset_resolver_stats['passed']}/{asset_resolver_stats['total']}")
        for error in asset_resolver_errors:
            print(f'- {error}')
    else:
        print(f"PASS asset resolver: {asset_resolver_stats['passed']}/{asset_resolver_stats['total']}")

    data_errors, data_stats = validate_data_resolver()
    if data_errors:
        failed = True
        print(f"FAIL data resolver: {data_stats['passed']}/{data_stats['total']}")
        for error in data_errors:
            print(f'- {error}')
    else:
        print(f"PASS data resolver: {data_stats['passed']}/{data_stats['total']}")

    document_resolver_errors, document_resolver_stats = validate_document_resolver()
    if document_resolver_errors:
        failed = True
        print(f"FAIL document resolver: {document_resolver_stats['passed']}/{document_resolver_stats['total']}")
        for error in document_resolver_errors:
            print(f'- {error}')
    else:
        print(f"PASS document resolver: {document_resolver_stats['passed']}/{document_resolver_stats['total']}")

    source_errors, source_stats = validate_source_resolver()
    if source_errors:
        failed = True
        print(f"FAIL source resolver: {source_stats['passed']}/{source_stats['total']}")
        for error in source_errors:
            print(f'- {error}')
    else:
        print(f"PASS source resolver: {source_stats['passed']}/{source_stats['total']}")

    result_passed, result_total, result_failures = validate_resolution_result_cases()
    if result_failures:
        failed = True
        print(f'FAIL resolution result gate: {result_passed}/{result_total}')
        for failure in result_failures:
            print(f'- {failure}')
    else:
        print(f'PASS resolution result gate: {result_passed}/{result_total}')

    compiled_errors, compiled_stats = validate_all_compiled_decks()
    if compiled_errors:
        failed = True
        print('FAIL compiled deck promotion baseline')
        for error in compiled_errors:
            print(f'- {error}')
    else:
        print(
            f"PASS compiled deck promotion baseline: fixtures={compiled_stats['fixtures']} "
            f"slides={compiled_stats['slides']} requests={compiled_stats['requests']} "
            f"pending={compiled_stats['pending']}"
        )

    passed, total, case_failures = evaluate_cases()
    if case_failures:
        failed = True
        print(f'FAIL selector holdout: {passed}/{total}')
        for case_id, detail in case_failures:
            print(f'- {case_id}: {detail}')
    else:
        print(f'PASS selector holdout: {passed}/{total}')

    totals = {'slides': 0, 'family': 0, 'archetype': 0, 'top3_archetype': 0, 'composition': 0, 'density': 0}
    for fixture in fixtures:
        counts, _ = evaluate_fixture(fixture)
        for key in totals:
            totals[key] += counts[key]

    n = totals['slides']
    print('SELECTOR IN-SAMPLE REGRESSION')
    print(f"- family top1: {totals['family']}/{n} ({pct(totals['family'], n):.1f}%)")
    print(f"- archetype top1: {totals['archetype']}/{n} ({pct(totals['archetype'], n):.1f}%)")
    print(f"- composition top1: {totals['composition']}/{n} ({pct(totals['composition'], n):.1f}%)")
    print(f"- density heuristic: {totals['density']}/{n} ({pct(totals['density'], n):.1f}%)")

    if totals['family'] != n or totals['archetype'] != n or totals['composition'] != n:
        failed = True
        print('FAIL selector in-sample regression drift')

    if failed:
        print('\nREGRESSION FAILED')
        return 1
    print('\nREGRESSION PASS')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
