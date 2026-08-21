#!/usr/bin/env python3
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path

from jsonschema import Draft202012Validator

from diagnostics import make_diagnostic
from select_expressions import ROOT, load, select_fixture


def gather_sources(proof_id, proofs_by_id, seen=None):
    seen = seen or set()
    if proof_id in seen or proof_id not in proofs_by_id:
        return set()
    seen.add(proof_id)
    proof = proofs_by_id[proof_id]
    result = set(proof.get('source_refs', []))
    for ref in proof.get('evidence_refs', []):
        result |= gather_sources(ref, proofs_by_id, seen)
    return result


def choose_archetype(selection, slide):
    family = selection['composition_family']
    expr_family = selection['expression_family']
    if family == 'center_stage':
        if expr_family == 'decision_summary' or selection['expression_id'] in {'executive-summary', 'executive-answer'}:
            return 'center-stage-decision'
        if expr_family in {'metric', 'chart', 'diagram'}:
            return 'center-stage-proof'
        return 'center-stage-message'
    if family == 'split' and selection['expression_id'] == 'causal-diagram' and slide['role'] == 'explain':
        return 'split-explain-wide'
    return {
        'dominant_visual': 'dominant-visual-rail',
        'asymmetric_split': 'asymmetric-split-visual',
        'editorial': 'editorial-open',
        'full_bleed': 'full-bleed-stage',
        'layered': 'layered-diagram',
        'matrix': 'matrix-with-rail',
        'sequence': 'sequence-with-support',
        'split': 'split-two-pane',
    }.get(family)


def binding_for(kind, slide, selection, proof_refs, source_refs, action_refs, brand_ref):
    if kind == 'headline':
        claim = slide.get('claim')
        return {'type': 'claim', 'refs': [claim['id']]} if claim else {'type': 'none', 'refs': []}
    if kind == 'primary':
        return {'type': 'expression', 'refs': [selection['expression_id']]}
    if kind in {'secondary', 'tertiary'}:
        if action_refs:
            return {'type': 'actions', 'refs': action_refs}
        if proof_refs:
            return {'type': 'proof', 'refs': proof_refs}
        return {'type': 'none', 'refs': []}
    if kind == 'source':
        return {'type': 'sources', 'refs': source_refs} if source_refs else {'type': 'none', 'refs': []}
    if kind == 'brand':
        return {'type': 'brand', 'refs': [brand_ref]} if brand_ref else {'type': 'none', 'refs': []}
    return {'type': 'none', 'refs': []}


def compile_fixture(fixture: Path):
    layout_catalog_doc = load(ROOT / 'catalog' / 'region-layout-catalog.json')
    archetypes = {x['id']: x for x in layout_catalog_doc['archetypes']}
    contract_schema = load(ROOT / 'schemas' / 'region-layout-contract.schema.json')
    validator = Draft202012Validator(contract_schema)

    selections = {x['slide_id']: x for x in select_fixture(fixture)}
    slides = sorted(load(fixture / 'slides.json'), key=lambda x: x['order'])
    proofs_by_id = {x['id']: x for x in load(fixture / 'proofs.json')}
    deck = load(fixture / 'deck-brief.json')
    brand_ref = deck.get('brand', {}).get('pack_ref', '')

    contracts = []
    diagnostics = []
    for slide in slides:
        sid = slide['id']
        selection = selections[sid]
        if 'diagnostic' in selection:
            diagnostics.append(selection['diagnostic'])
            continue
        archetype_id = choose_archetype(selection, slide)
        if not archetype_id or archetype_id not in archetypes:
            diagnostics.append(make_diagnostic(
                code='NO_LAYOUT_FIT',
                severity='error',
                owner='layout',
                message='No region-layout archetype matches the selected composition.',
                artifact={'deck_id': deck['deck_id'], 'slide_id': sid},
                details={'composition_family': selection.get('composition_family'), 'expression_id': selection.get('expression_id')},
                repair={'strategy': 'fallback_variant', 'target_owner': 'layout', 'notes': 'Select another composition family or extend the region-layout catalog.'},
            ))
            continue
        archetype = archetypes[archetype_id]

        proof_refs = list(slide.get('proof_refs', []))
        source_refs = sorted({s for p in proof_refs for s in gather_sources(p, proofs_by_id)})
        action_refs = list(slide.get('action_refs', []))
        regions = {}
        for name, region in archetype['regions'].items():
            binding = binding_for(region['kind'], slide, selection, proof_refs, source_refs, action_refs, brand_ref)
            if not region['required'] and binding['type'] == 'none':
                continue
            compiled = {k: v for k, v in region.items() if k != 'required'}
            compiled['binding'] = binding
            regions[name] = compiled

        reading_order = [name for name in archetype['reading_order'] if name in regions]
        contract = {
            'schema_version': '0.2.0',
            'slide_id': sid,
            'archetype_id': archetype_id,
            'family': archetype['family'],
            'expression': {'id': selection['expression_id'], 'family': selection['expression_family']},
            'density': selection['estimated_density'],
            'rhythm_beat': selection['rhythm_beat'],
            'regions': regions,
            'reading_order': reading_order,
            'anchor': archetype['anchor'],
            'constraints': copy.deepcopy(archetype['constraints']),
            'compiler_metadata': {'compiler': 'region-layout-prototype', 'catalog_version': layout_catalog_doc['catalog_version']},
        }
        for err in validator.iter_errors(contract):
            where = '.'.join(str(x) for x in err.absolute_path) or '<root>'
            diagnostics.append(make_diagnostic(
                code='NO_LAYOUT_FIT',
                severity='error',
                owner='layout',
                message='Compiled region-layout contract failed schema validation.',
                artifact={'deck_id': deck['deck_id'], 'slide_id': sid, 'layout_id': archetype_id},
                details={'schema_path': where, 'schema_error': err.message},
                repair={'strategy': 'fallback_variant', 'target_owner': 'layout', 'notes': 'Repair the archetype or select a different layout candidate.'},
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
        print('FAIL region layout compile')
        for diagnostic in diagnostics:
            print(json.dumps(diagnostic, ensure_ascii=False))
        return 1
    print(json.dumps(contracts, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
