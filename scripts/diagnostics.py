#!/usr/bin/env python3
from __future__ import annotations

import json
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
_SCHEMA = None


def _schema():
    global _SCHEMA
    if _SCHEMA is None:
        with (ROOT / 'schemas' / 'compile-diagnostic.schema.json').open('r', encoding='utf-8') as f:
            _SCHEMA = json.load(f)
    return _SCHEMA


def make_diagnostic(*, code, severity, owner, message, artifact=None, details=None, repair=None):
    diagnostic = {
        'schema_version': '0.1.0',
        'code': code,
        'severity': severity,
        'owner': owner,
        'message': message,
    }
    if artifact:
        diagnostic['artifact'] = artifact
    if details:
        diagnostic['details'] = details
    if repair:
        diagnostic['repair'] = repair

    errors = list(Draft202012Validator(_schema()).iter_errors(diagnostic))
    if errors:
        rendered = '; '.join(e.message for e in errors)
        raise ValueError(f'invalid compile diagnostic: {rendered}')
    return diagnostic


def format_diagnostic(diagnostic):
    artifact = diagnostic.get('artifact', {})
    target = artifact.get('slide_id') or artifact.get('proof_id') or artifact.get('deck_id') or '-'
    return f"{diagnostic['severity'].upper()} {diagnostic['code']} [{target}] {diagnostic['message']}"
