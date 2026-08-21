#!/usr/bin/env python3
from __future__ import annotations

from jsonschema import Draft202012Validator

from compile_region_layouts import ROOT, compile_fixture, load


def overlap(a, b):
    return (
        a['x'] < b['x'] + b['w'] and a['x'] + a['w'] > b['x']
        and a['y'] < b['y'] + b['h'] and a['y'] + a['h'] > b['y']
    )


def validate_layout_catalog():
    errors = []
    catalog = load(ROOT / 'catalog' / 'region-layout-catalog.json')
    schema = load(ROOT / 'schemas' / 'region-layout-catalog.schema.json')
    validator = Draft202012Validator(schema)
    for error in validator.iter_errors(catalog):
        where = '.'.join(str(x) for x in error.absolute_path) or '<root>'
        errors.append(f'SCHEMA region-layout-catalog:{where}: {error.message}')

    ids = set()
    for a in catalog.get('archetypes', []):
        if a['id'] in ids:
            errors.append(f"LAYOUT CATALOG duplicate id={a['id']}")
        ids.add(a['id'])
        if a['anchor'] not in a['regions']:
            errors.append(f"LAYOUT CATALOG {a['id']}: anchor missing")
        for name in a['reading_order']:
            if name not in a['regions']:
                errors.append(f"LAYOUT CATALOG {a['id']}: reading_order references {name}")
        for name, r in a['regions'].items():
            if r['x'] + r['w'] > 1 + 1e-9 or r['y'] + r['h'] > 1 + 1e-9:
                errors.append(f"LAYOUT CATALOG {a['id']}:{name}: exceeds canvas")
        if not a['constraints']['collision_allowed']:
            names = list(a['regions'])
            for i, left in enumerate(names):
                for right in names[i + 1:]:
                    if overlap(a['regions'][left], a['regions'][right]):
                        errors.append(f"LAYOUT CATALOG {a['id']}: overlap {left}<->{right}")
    return errors


def validate_compiled_contracts():
    errors = []
    stats = {'fixtures': 0, 'slides': 0, 'archetypes': set()}
    for fixture in sorted(p for p in (ROOT / 'fixtures').iterdir() if p.is_dir() and (p / 'deck-brief.json').exists()):
        contracts, compile_errors = compile_fixture(fixture)
        stats['fixtures'] += 1
        stats['slides'] += len(contracts)
        errors.extend(f'{fixture.name}: {e}' for e in compile_errors)
        for c in contracts:
            stats['archetypes'].add(c['archetype_id'])
            if c['anchor'] not in c['regions']:
                errors.append(f"{fixture.name}/{c['slide_id']}: anchor missing from compiled regions")
            if 'primary' not in c['regions']:
                errors.append(f"{fixture.name}/{c['slide_id']}: primary region missing")
            for name in c['reading_order']:
                if name not in c['regions']:
                    errors.append(f"{fixture.name}/{c['slide_id']}: reading_order references missing region {name}")
            if not c['constraints']['collision_allowed']:
                names = list(c['regions'])
                for i, left in enumerate(names):
                    for right in names[i + 1:]:
                        if overlap(c['regions'][left], c['regions'][right]):
                            errors.append(f"{fixture.name}/{c['slide_id']}: compiled overlap {left}<->{right}")
    return errors, stats


def main() -> int:
    errors = validate_layout_catalog()
    compiled_errors, stats = validate_compiled_contracts()
    errors.extend(compiled_errors)
    if errors:
        print('FAIL region layout system')
        for e in errors:
            print(f'- {e}')
        return 1
    print('PASS region layout system')
    print(f"- fixtures={stats['fixtures']} slides={stats['slides']} archetypes_used={len(stats['archetypes'])}")
    print(f"- used={','.join(sorted(stats['archetypes']))}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
