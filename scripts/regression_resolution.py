#!/usr/bin/env python3
from __future__ import annotations

from validate_asset_resolver import validate_all as validate_asset_resolver
from validate_compiled_deck_promotion import validate_all as validate_promotion_transitions
from validate_compiled_decks import validate_all as validate_compiled_decks
from validate_content_resolver import validate_all as validate_content_resolver
from validate_data_resolver import validate_all as validate_data_resolver
from validate_document_resolver import validate_all as validate_document_resolver
from validate_document_summary_resolver import validate_all as validate_document_summary_resolver
from validate_resolution_results import validate_cases as validate_resolution_results
from validate_resolution_runner import validate_all as validate_resolution_runner
from validate_source_resolver import validate_all as validate_source_resolver


def _case(name, fn):
    errors, stats = fn()
    if errors:
        print(f"FAIL {name}: {stats}")
        for error in errors:
            print(f"- {error}")
        return False
    print(f"PASS {name}: {stats}")
    return True


def main() -> int:
    ok = True
    ok &= _case("source resolver", validate_source_resolver)
    ok &= _case("asset resolver", validate_asset_resolver)
    ok &= _case("data resolver", validate_data_resolver)
    ok &= _case("document resolver", validate_document_resolver)
    ok &= _case("document summary resolver", validate_document_summary_resolver)
    ok &= _case("content resolver", validate_content_resolver)
    ok &= _case("resolution runner", validate_resolution_runner)

    passed, total, failures = validate_resolution_results()
    if failures:
        ok = False
        print(f"FAIL resolution result gate: {passed}/{total}")
        for failure in failures:
            print(f"- {failure}")
    else:
        print(f"PASS resolution result gate: {passed}/{total}")

    ok &= _case("compiled deck pending baseline", validate_compiled_decks)
    ok &= _case("compiled deck promotion transitions", validate_promotion_transitions)

    print("\nRESOLUTION REGRESSION PASS" if ok else "\nRESOLUTION REGRESSION FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
