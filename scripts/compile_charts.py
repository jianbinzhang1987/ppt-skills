#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from jsonschema import Draft202012Validator

from compile_region_layouts import gather_sources
from diagnostics import make_diagnostic
from project_design import require_project_brand
from select_expressions import ROOT, load, select_fixture


CHART_KIND_BY_EXPRESSION = {
    'trend-chart': 'line',
    'forecast-chart': 'scenario_lines',
    'benchmark-chart': 'benchmark_bar',
    'variance-chart': 'waterfall',
    'association-chart': 'scatter_interval',
}


def benchmark_role(proof):
    kind = proof.get('benchmark', {}).get('type')
    return {
        'target': 'target',
        'baseline': 'baseline',
        'peer': 'peer',
        'previous_period': 'prior_period',
        'prior_year': 'prior_period',
        'custom': 'custom',
        'industry': 'peer',
    }.get(kind, 'none')


def uncertainty_contract(proof):
    u = proof.get('uncertainty', {})
    level = u.get('level', 'none')
    stats = proof.get('statistics', {})
    if u.get('scenarios') or u.get('basis') == 'scenario':
        representation = 'scenario'
    elif stats.get('confidence_interval'):
        representation = 'interval'
    elif level == 'none':
        representation = 'none'
    else:
        representation = 'note'
    return {
        'level': level,
        'representation': representation,
        'required': representation in {'scenario', 'interval', 'band'},
    }


def chart_encoding(expression_id, proof):
    if expression_id == 'trend-chart':
        return {'x': 'time', 'y': 'metric', 'series_role': 'segment' if any('cohort' in x for x in proof.get('preferred_expressions', [])) else 'comparison', 'benchmark_role': benchmark_role(proof)}
    if expression_id == 'forecast-chart':
        return {'x': 'time', 'y': 'metric', 'series_role': 'scenario', 'benchmark_role': benchmark_role(proof)}
    if expression_id == 'benchmark-chart':
        return {'x': 'category', 'y': 'metric', 'series_role': 'comparison', 'benchmark_role': benchmark_role(proof)}
    if expression_id == 'variance-chart':
        return {'x': 'category', 'y': 'delta', 'series_role': 'comparison', 'benchmark_role': benchmark_role(proof)}
    if expression_id == 'association-chart':
        return {'x': 'value', 'y': 'estimate', 'series_role': 'association', 'benchmark_role': 'none'}
    raise KeyError(expression_id)


def annotations_for(proof):
    annotations = []
    benchmark = proof.get('benchmark')
    if benchmark and benchmark.get('label'):
        annotations.append({'type': 'benchmark', 'label': benchmark['label']})
    uncertainty = proof.get('uncertainty', {})
    for i, assumption in enumerate(uncertainty.get('assumptions', []), start=1):
        annotations.append({'type': 'assumption', 'label': assumption, 'ref': f'assumption.{i}'})
    scenarios = uncertainty.get('scenarios', [])
    if scenarios:
        annotations.append({'type': 'scenario', 'label': ', '.join(scenarios)})
    ci = proof.get('statistics', {}).get('confidence_interval')
    if ci:
        annotations.append({'type': 'interval', 'label': f"{int(ci.get('level', 0.95) * 100)}% interval"})
    if proof.get('kind') == 'correlation' and uncertainty.get('level') in {'medium', 'high'}:
        annotations.append({'type': 'caution', 'label': 'Association does not by itself establish causality.'})
    return annotations


def local_layout_for(expression_id, has_annotations):
    if expression_id == 'forecast-chart':
        plot = {'x': 0.00, 'y': 0.00, 'w': 0.73, 'h': 1.00}
        rail = {'x': 0.78, 'y': 0.02, 'w': 0.22, 'h': 0.96}
    elif expression_id == 'association-chart':
        plot = {'x': 0.00, 'y': 0.00, 'w': 0.80, 'h': 1.00}
        rail = {'x': 0.84, 'y': 0.05, 'w': 0.16, 'h': 0.90}
    else:
        plot = {'x': 0.00, 'y': 0.00, 'w': 0.78, 'h': 1.00}
        rail = {'x': 0.82, 'y': 0.05, 'w': 0.18, 'h': 0.90}
    result = {'plot': plot}
    if has_annotations:
        result['annotation_rail'] = rail
    return result


def compile_fixture(fixture: Path):
    selections = {x['slide_id']: x for x in select_fixture(fixture)}
    slides = {x['id']: x for x in load(fixture / 'slides.json')}
    proofs_by_id = {x['id']: x for x in load(fixture / 'proofs.json')}
    brand = require_project_brand(fixture)
    deck = load(fixture / 'deck-brief.json')
    validator = Draft202012Validator(load(ROOT / 'schemas' / 'chart-contract.schema.json'))

    chart_style = brand.get('data_visualization', {}).get('charts', {})
    contracts = []
    diagnostics = []

    for sid, selection in selections.items():
        if 'diagnostic' in selection:
            continue
        if selection['expression_family'] != 'chart':
            continue
        expression_id = selection['expression_id']
        chart_kind = CHART_KIND_BY_EXPRESSION.get(expression_id)
        if not chart_kind:
            diagnostics.append(make_diagnostic(
                code='PROOF_EXPRESSION_MISMATCH',
                severity='error',
                owner='visual',
                message='Selected chart expression has no internal chart compiler mapping.',
                artifact={'deck_id': deck['deck_id'], 'slide_id': sid},
                details={'expression_id': expression_id},
                repair={'strategy': 'reselect_expression', 'target_owner': 'visual', 'notes': 'Add a chart compiler mapping or choose a supported chart archetype.'},
            ))
            continue

        slide = slides[sid]
        proof_candidates = [proofs_by_id[r] for r in slide.get('proof_refs', []) if r in proofs_by_id and proofs_by_id[r]['family'] == 'quantitative']
        if not proof_candidates:
            diagnostics.append(make_diagnostic(
                code='PROOF_EXPRESSION_MISMATCH',
                severity='error',
                owner='proof',
                message='Chart expression requires a quantitative proof.',
                artifact={'deck_id': deck['deck_id'], 'slide_id': sid},
                details={'expression_id': expression_id, 'proof_refs': slide.get('proof_refs', [])},
                repair={'strategy': 'repair_proof', 'target_owner': 'proof', 'notes': 'Attach a quantitative proof or choose a non-chart expression.'},
            ))
            continue
        proof = proof_candidates[0]
        source_refs = sorted(gather_sources(proof['id'], proofs_by_id))
        annotations = annotations_for(proof)
        uncertainty = uncertainty_contract(proof)
        preserve_values = proof.get('fidelity', {}).get('preserve_values', 'normal')

        contract = {
            'schema_version': '0.1.0',
            'slide_id': sid,
            'target_region': 'primary',
            'expression_id': expression_id,
            'proof_id': proof['id'],
            'chart_kind': chart_kind,
            'data_binding': {
                'mode': 'proof_ref',
                'proof_ref': proof['id'],
                'source_refs': source_refs,
                'status': 'semantic_only',
            },
            'encoding': chart_encoding(expression_id, proof),
            'uncertainty': uncertainty,
            'annotations': annotations,
            'local_layout': local_layout_for(expression_id, bool(annotations)),
            'style': {
                'gridlines': chart_style.get('gridlines', 'minimal'),
                'legend': chart_style.get('legend', 'direct_label'),
                'label_mode': 'direct' if chart_style.get('legend') == 'direct_label' else 'selective',
                'palette_mode': chart_style.get('palette_mode', 'semantic'),
            },
            'fidelity': {
                'preserve_values': preserve_values,
                'allow_synthetic_series': False,
                'uncertainty_required': uncertainty['required'],
            },
        }
        for err in validator.iter_errors(contract):
            where = '.'.join(str(x) for x in err.absolute_path) or '<root>'
            diagnostics.append(make_diagnostic(
                code='PROOF_EXPRESSION_MISMATCH',
                severity='error',
                owner='visual',
                message='Compiled chart contract failed schema validation.',
                artifact={'deck_id': deck['deck_id'], 'slide_id': sid, 'proof_id': proof['id']},
                details={'schema_path': where, 'schema_error': err.message},
                repair={'strategy': 'reselect_expression', 'target_owner': 'visual', 'notes': 'Repair chart compiler mapping or proof semantics.'},
            ))
        contracts.append(contract)

    return contracts, diagnostics


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('fixture', nargs='?', default='fixtures/ceo-strategy')
    args = ap.parse_args()
    fixture = Path(args.fixture)
    if not fixture.is_absolute():
        fixture = ROOT / fixture
    contracts, diagnostics = compile_fixture(fixture)
    if diagnostics:
        print('FAIL chart compile')
        for d in diagnostics:
            print(json.dumps(d, ensure_ascii=False))
        return 1
    print(json.dumps(contracts, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
