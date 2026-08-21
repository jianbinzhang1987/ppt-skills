#!/usr/bin/env python3
from __future__ import annotations

from compile_charts import ROOT, compile_fixture, load


def validate_all_charts():
    errors = []
    stats = {'fixtures': 0, 'charts': 0, 'kinds': set()}
    for fixture in sorted(p for p in (ROOT / 'fixtures').iterdir() if p.is_dir() and (p / 'deck-brief.json').exists()):
        contracts, diagnostics = compile_fixture(fixture)
        stats['fixtures'] += 1
        stats['charts'] += len(contracts)
        for d in diagnostics:
            errors.append(f"{fixture.name}: {d['code']} {d['message']}")
        for c in contracts:
            stats['kinds'].add(c['chart_kind'])
            if c['target_region'] != 'primary':
                errors.append(f"{fixture.name}/{c['slide_id']}: chart must target primary region")
            if c['fidelity']['allow_synthetic_series'] is not False:
                errors.append(f"{fixture.name}/{c['slide_id']}: synthetic series must be forbidden")
            for name, box in c['local_layout'].items():
                if box['x'] + box['w'] > 1 + 1e-9 or box['y'] + box['h'] > 1 + 1e-9:
                    errors.append(f"{fixture.name}/{c['slide_id']}:{name}: local box exceeds primary region")
            if c['chart_kind'] == 'scenario_lines' and c['uncertainty']['representation'] not in {'scenario', 'note'}:
                errors.append(f"{fixture.name}/{c['slide_id']}: scenario chart lost forecast uncertainty")
            if c['chart_kind'] == 'scatter_interval' and c['uncertainty']['representation'] != 'interval':
                errors.append(f"{fixture.name}/{c['slide_id']}: scatter interval chart must preserve interval uncertainty")
            if c['uncertainty']['required'] and c['uncertainty']['representation'] == 'none':
                errors.append(f"{fixture.name}/{c['slide_id']}: required uncertainty has no representation")
    return errors, stats


def main() -> int:
    errors, stats = validate_all_charts()
    if errors:
        print('FAIL chart compiler')
        for e in errors:
            print(f'- {e}')
        return 1
    print('PASS chart compiler')
    print(f"- fixtures={stats['fixtures']} charts={stats['charts']} kinds={','.join(sorted(stats['kinds']))}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
