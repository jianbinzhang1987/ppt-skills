#!/usr/bin/env python3
from __future__ import annotations

from collections import Counter
from estimate_content_budget import estimate_all


def validate_all():
    reports, errors = estimate_all()
    out=list(errors)
    counts=Counter(r['status'] for r in reports)
    for r in reports:
        if r['status'] == 'fail':
            out.append(f"{r['fixture']}/{r['slide_id']}: content budget status=fail")
    return out, dict(counts)


def main():
    errors,stats=validate_all()
    if errors:
        print('FAIL content budget');[print('- '+e) for e in errors];return 1
    print(f"PASS content budget\n- {stats}")
    return 0
if __name__=='__main__': raise SystemExit(main())
