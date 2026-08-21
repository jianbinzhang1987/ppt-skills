#!/usr/bin/env python3
from __future__ import annotations

from select_expressions import ROOT, load, select_slide


def evaluate_cases():
    catalog = load(ROOT / 'catalog' / 'expression-catalog.json')['expressions']
    cases = load(ROOT / 'tests' / 'selector-cases.json')
    passed = 0
    failures = []

    for case in cases:
        slide = {
            'id': 's01',
            'role': case['role'],
            'context': {'stage': case.get('stage', {})},
        }
        proofs = case.get('proofs', [])
        rhythm = case['rhythm']
        if case.get('brand_pack_ref'):
            brand = load(ROOT / 'catalog' / 'brand-packs' / f"{case['brand_pack_ref']}.json")
        else:
            brand = {
                'family': case['brand_family'],
                'visual_grammar': {
                    'composition': {
                        'preferred_families': [],
                        'discouraged_families': [],
                        'asymmetry': 'medium',
                    },
                    'whitespace': 'medium',
                },
            }
        deck = {'deck_id': f"selector-case-{case['id']}", 'delivery': {'mode': case['delivery']}}
        result = select_slide(
            slide=slide,
            proofs=proofs,
            deck=deck,
            brand=brand,
            rhythm=rhythm,
            catalog=catalog,
        )
        expected_diagnostic = case.get('expected_diagnostic')
        if 'diagnostic' in result:
            if expected_diagnostic and result['diagnostic']['code'] == expected_diagnostic:
                passed += 1
            else:
                failures.append((case['id'], result['diagnostic']))
            continue
        if expected_diagnostic:
            failures.append((case['id'], {
                'expected_diagnostic': expected_diagnostic,
                'selected': f"{result['expression_id']} -> {result['composition_family']}"
            }))
            continue

        expression_ok = result['expression_id'] == case['expected_expression']
        composition_ok = result['composition_family'] == case['expected_composition']
        if expression_ok and composition_ok:
            passed += 1
        else:
            failures.append((case['id'], {
                'expected': f"{case['expected_expression']} -> {case['expected_composition']}",
                'selected': f"{result['expression_id']} -> {result['composition_family']}",
                'density': result['estimated_density'],
                'top3': [c['id'] for c in result['top_candidates']],
            }))

    return passed, len(cases), failures


def main() -> int:
    passed, total, failures = evaluate_cases()
    print(f"selector holdout cases: {passed}/{total} ({100.0 * passed / total:.1f}%)")
    if failures:
        print('FAILURES')
        for case_id, detail in failures:
            print(f"- {case_id}: {detail}")
        return 1
    print('PASS all selector holdout cases')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
