#!/usr/bin/env python3
from __future__ import annotations

import json
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]


def load(path: Path):
    with path.open('r', encoding='utf-8') as f:
        return json.load(f)


def validate_catalog() -> list[str]:
    errors: list[str] = []
    catalog = load(ROOT / 'catalog' / 'expression-catalog.json')
    schema = load(ROOT / 'schemas' / 'expression-catalog.schema.json')
    validator = Draft202012Validator(schema)
    for error in sorted(validator.iter_errors(catalog), key=lambda e: list(e.absolute_path)):
        location = '.'.join(str(p) for p in error.absolute_path) or '<root>'
        errors.append(f'SCHEMA expression-catalog:{location}: {error.message}')

    ids: set[str] = set()
    aliases: dict[str, str] = {}
    for entry in catalog.get('expressions', []):
        eid = entry.get('id')
        if eid in ids:
            errors.append(f'CATALOG duplicate expression id={eid!r}')
        ids.add(eid)

        seen_compositions: set[tuple[str, str]] = set()
        for c in entry.get('composition_candidates', []):
            key = (c.get('family'), c.get('variant'))
            if key in seen_compositions:
                errors.append(f'CATALOG {eid}: duplicate composition candidate={key!r}')
            seen_compositions.add(key)

        for alias in entry.get('aliases', []):
            owner = aliases.get(alias)
            if owner and owner != eid:
                errors.append(f'CATALOG alias={alias!r} belongs to both {owner!r} and {eid!r}')
            aliases[alias] = eid

        compatibility = entry.get('compatibility', {})
        if compatibility.get('requires_proof') is False and compatibility.get('proof_kinds'):
            # Allowed, but only useful when the same expression also supports proved slides.
            roles = set(compatibility.get('roles', []))
            if not roles & {'open', 'transition', 'claim', 'close'}:
                errors.append(f'CATALOG {eid}: proof-optional expression has no low-proof narrative role')

    return errors


def main() -> int:
    errors = validate_catalog()
    if errors:
        print('FAIL expression catalog')
        for error in errors:
            print(f'- {error}')
        return 1
    catalog = load(ROOT / 'catalog' / 'expression-catalog.json')
    aliases = sum(len(e.get('aliases', [])) for e in catalog['expressions'])
    print('PASS expression catalog')
    print(f"- archetypes={len(catalog['expressions'])} aliases={aliases}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
