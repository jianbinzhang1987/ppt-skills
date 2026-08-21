#!/usr/bin/env python3
from __future__ import annotations

import json
from pathlib import Path

from select_expressions import ROOT, load, select_fixture


def evaluate_fixture(fixture: Path):
    catalog_entries = load(ROOT / 'catalog' / 'expression-catalog.json')['expressions']
    catalog = {e['id']: e for e in catalog_entries}
    gold = {x['slide_id']: x for x in load(fixture / 'layout-contracts.json')}
    selected = select_fixture(fixture)

    counts = {'slides': 0, 'family': 0, 'archetype': 0, 'top3_archetype': 0, 'composition': 0, 'density': 0}
    misses = []
    for row in selected:
        sid = row['slide_id']
        if 'diagnostic' in row:
            misses.append((sid, row['diagnostic']))
            continue
        g = gold[sid]
        counts['slides'] += 1
        family_ok = row['expression_family'] == g['expression']['family']
        entry = catalog[row['expression_id']]
        archetype_ok = g['expression']['type'] in entry.get('aliases', [])
        top3_ok = any(g['expression']['type'] in catalog[c['id']].get('aliases', []) for c in row['top_candidates'])
        composition_ok = row['composition_family'] == g['layout']['family']
        density_ok = row['estimated_density'] == g['layout']['density']
        counts['family'] += int(family_ok)
        counts['archetype'] += int(archetype_ok)
        counts['top3_archetype'] += int(top3_ok)
        counts['composition'] += int(composition_ok)
        counts['density'] += int(density_ok)
        if not (family_ok and archetype_ok and composition_ok):
            misses.append((sid, {
                'gold': f"{g['expression']['family']}/{g['expression']['type']} -> {g['layout']['family']}",
                'selected': f"{row['expression_family']}/{row['expression_id']} -> {row['composition_family']}",
                'density': f"{row['estimated_density']} vs {g['layout']['density']}",
                'top3': [c['id'] for c in row['top_candidates']],
            }))
    return counts, misses


def pct(n, d):
    return 0.0 if not d else 100.0 * n / d


def main():
    totals = {'slides': 0, 'family': 0, 'archetype': 0, 'top3_archetype': 0, 'composition': 0, 'density': 0}
    all_misses = []
    fixtures = sorted(p for p in (ROOT / 'fixtures').iterdir() if p.is_dir() and (p / 'layout-contracts.json').exists())
    for fixture in fixtures:
        counts, misses = evaluate_fixture(fixture)
        for k in totals:
            totals[k] += counts[k]
        print(f"{fixture.name}: family={pct(counts['family'], counts['slides']):.0f}% archetype={pct(counts['archetype'], counts['slides']):.0f}% top3={pct(counts['top3_archetype'], counts['slides']):.0f}% composition={pct(counts['composition'], counts['slides']):.0f}% density={pct(counts['density'], counts['slides']):.0f}%")
        for miss in misses:
            all_misses.append((fixture.name, *miss))

    n = totals['slides']
    print('\nTOTAL')
    print(f"- slides: {n}")
    print(f"- expression family top1: {totals['family']}/{n} ({pct(totals['family'], n):.1f}%)")
    print(f"- expression archetype top1: {totals['archetype']}/{n} ({pct(totals['archetype'], n):.1f}%)")
    print(f"- expression archetype top3: {totals['top3_archetype']}/{n} ({pct(totals['top3_archetype'], n):.1f}%)")
    print(f"- composition family top1: {totals['composition']}/{n} ({pct(totals['composition'], n):.1f}%)")
    print(f"- density heuristic: {totals['density']}/{n} ({pct(totals['density'], n):.1f}%)")
    if all_misses:
        print('\nMISSES')
        for fixture, sid, detail in all_misses:
            print(f"- {fixture}/{sid}: {detail}")


if __name__ == '__main__':
    main()
