# Source / Resolution Reference

Read this reference when a compiled slide needs real data, document content, supporting copy, or a visual asset.

## Resolution principle

A compiled expression may know *what* must be shown without yet possessing the final source-bound payload.

Do not blur these states.

```text
semantic_only
resolved
blocked
```

## Source lineage

```text
Source Registry
  → Source Adapter
  → Source Snapshot
  → Resolver
  → Resolution Result
  → Promotion Gate
```

A Registry entry is metadata. A Snapshot proves what artifact was actually read.

## Source Snapshot

A resolved Snapshot binds:

```text
source_ref
path
fingerprint
locator
extraction method
raw extracted payload
trust
rights
```

A blocked Snapshot is a valid result.

Typical blockers:

```text
SOURCE_NOT_FOUND
SOURCE_UNREADABLE
LOCATOR_NOT_FOUND
UNSUPPORTED_SOURCE_TYPE
MANUAL_REVIEW_REQUIRED
```

Do not replace these with guessed content.

## Data Resolver

Spreadsheet semantics require an explicit Data Mapping Contract.

The resolver must not infer that “column B looks like revenue” or “the last column is probably target”.

### Metric mapping

Explicitly identify the value cell and optional:

```text
unit
label
benchmark
```

### Chart mapping

Explicitly identify:

```text
category column
data row range
series ID / label / value column
optional lower / upper uncertainty columns
```

The mapping is bound to `snapshot_sha256`. If the source file changes, promotion must stop until mapping is reviewed/recreated.

## Document Resolver

Deterministic document resolution may safely provide:

```text
citations
locators
exact extracted text
```

Summarization is a semantic transformation and must use the reviewed Content Draft path.

## Content Resolver

Content drafts may author:

```text
supporting summary items
source summaries
```

Every generated support item must carry allowed evidence/source references.

Require independent review:

```text
review.status = approved
no_invention = true
source_semantics_preserved = true
evidence_checked = true
```

Author and reviewer must be different identities.

## Proof closure

For a synthesis proof, allow reviewed supporting copy to cite the most specific leaf proof(s), not just the synthesis proof.

Example:

```text
Executive Summary proof
  ├─ Revenue variance proof
  ├─ Retention trend proof
  └─ Forecast proof
```

Each summary statement should cite the actual supporting child proof when possible.

## Asset Resolver

A visual asset is render-ready only after a resolved image Snapshot proves:

```text
real file path
source_type=image
SHA-256
size
rights / attribution
```

Do not generate a replacement image when an expected source asset is missing unless the user explicitly changes the art-direction/source policy and the new asset is clearly synthetic rather than documentary evidence.

## Promotion Gate

A `resolved` Result is not automatically trusted.

Validate:

- request/result identity;
- source/proof subset rules;
- source lineage;
- value verification for strict data;
- uncertainty preservation when required;
- citation verification;
- summary/source coverage;
- asset fingerprint binding.

Only then may `promotion_status` become `verified`.

## Production rule

If any required Result is pending/blocked/invalid:

```text
Compiled Deck ≠ render_ready
```

A QA preview may still be produced with an unresolved watermark, but a production PPTX must not be emitted as complete.
