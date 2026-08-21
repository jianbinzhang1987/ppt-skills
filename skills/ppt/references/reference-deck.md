# Reference Deck / Template Analysis

Read this reference when the user supplies an existing `.pptx`, corporate template, sales deck, board deck, or another presentation as a visual reference.

## Principle

A reference deck is **design evidence**, not a template to copy blindly.

Do not copy:

```text
claims
customer names
confidential data
slide wording
charts or source values
logos/assets without rights
layout coordinates as universal truth
```

Do extract reusable evidence about:

```text
theme fonts
color scheme
background usage
master/layout structure
native object density
geometry patterns
image/chart/table frequency
cross-slide rhythm
```

## Analysis pipeline

```text
Reference PPTX
→ analyze_reference_deck.py
→ Reference Deck Profile
→ derive_reference_design_profile.py
→ Reference Design Profile
→ brand/template review
→ approved Brand Pack / layout catalog / Deck Lock
```

The analyzer works at the OOXML/package level and should preserve a source fingerprint.

## Reference Deck Profile

The profile records:

```text
source sha256
slide size
slide/master/layout/theme counts
theme major/minor fonts
theme colors
explicit fonts / sizes / colors
observed slide backgrounds
per-slide text/media/chart/table density
per-slide layout relationship
geometry signatures
layout/geometry diversity
picture/chart frequency
```

Treat `occupied_area_estimate` as a structural estimate, not raster truth. Shape overlap is not subtracted.

## Reference Design Profile

The design profile separates confident evidence from fields that need review.

High/medium-confidence signals may include:

```text
theme typography
brand/accent color candidates
light/dark background tendency
whitespace tendency
visual-noise tendency
recurrent geometry layout candidates
```

Fields that normally remain unresolved until reviewed include:

```text
logo policy
photography/art direction
AI-generated image policy
iconography style
language tone
title-writing style
chart grammar
container/card policy
```

Do not fabricate those fields from OOXML metadata.

## Layout candidates and promotion gate

A repeated geometry signature is a candidate layout pattern, not automatically a production archetype.

Promotion pipeline:

```text
Reference Design Profile layout candidate
→ Reference Layout Review
→ structural / semantic validation
→ holdout compatibility cases
→ eligible_for_catalog
→ explicit catalog merge
→ full compiler/render regression
```

The Layout Review must explicitly define:

```text
semantic intent
layout family
compatible roles
compatible expression families
compatible densities
headline/primary/secondary/etc regions
reading order
anchor
overflow/collision policy
```

`promote_reference_layout.py` also checks production ID collisions, normalized canvas bounds, region overlap, observed-density consistency, and at least three distinct holdout role/expression/density combinations.

`eligible_for_catalog` does **not** mutate `catalog/region-layout-catalog.json`. Catalog merge remains an explicit maintenance step followed by full regression.

A layout copied from one reference slide without semantic generalization is not reusable design infrastructure.

## Reviewed Template Clone / Fill

When the user wants the output to preserve an existing corporate PowerPoint template, use a separate reviewed template path rather than treating geometry candidates as layouts automatically:

```text
Reference Deck Profile
→ Template Slide Review
→ Reviewed Template Slide Catalog
→ Compiled Deck
→ Template Match Plan
→ Template Execution Plan
→ clone/fill executor or semantic fallback
```

Template Slide Review must assign semantic compatibility explicitly:

```text
roles
expression ids / families
composition families
density
fill capabilities
content capacity
preservation policy
```

Every editable template slot must bind to a real OOXML target extracted by the Reference Deck Analyzer:

```text
slot kind=headline
→ source_target.shape_id=<real cNvPr id>
→ expected_kind=text_shape
```

Never locate a fill target using phrases such as “the second text box” or by approximate screen coordinates.

The current executor is intentionally narrow:

- safe all-clone text-only decks are supported;
- source slides containing charts/tables are blocked by the text-only executor to prevent stale factual content leakage;
- pictures require explicit preservation approval as brand/decorative media;
- chart/image/diagram replacement is not yet executed by the text-only backend;
- a plan containing semantic fallback or unresolved template selection is rejected because hybrid PPTX package merge is not yet implemented.

A successful Template Match therefore does **not** imply the current executor can render it. Matching and execution capability are separate gates.

## Brand review and controlled Brand Pack candidate

Do not automatically overwrite an existing Brand Pack from a reference deck.

`build_brand_pack_draft.py` applies this precedence:

```text
explicit Brand Review override
→ explicitly approved Reference Design signal
→ missing field / review_required
```

There is no hidden default layer.

A partial review is valid input. The builder returns `missing_fields` until all non-inferable decisions are resolved. If `approve_reference_signals=false`, the result is `rejected` and no candidate is produced.

Review decisions include, at minimum:

```text
brand id / family
identity + logo policy
typography weights
spacing / radius / shadow policy
composition semantics
container policy
hierarchy
background role policy
chart/table/diagram grammar
photography + generated-image policy
iconography
language tone / title style
```

Reference-derived colors, font families, whitespace, and visual-noise signals may enter the candidate only after explicit approval and may always be overridden by review.

Preferred source order:

```text
explicit user brand guide
→ approved Brand Pack
→ reviewed reference-deck evidence
→ generic design family
```

If reference evidence conflicts with an explicit brand guide, the explicit guide wins unless the user requests a migration/update.

## Commands

```bash
python3 scripts/analyze_reference_deck.py <reference.pptx> -o <reference-profile.json>

python3 scripts/derive_reference_design_profile.py \
  <reference-profile.json> \
  -o <reference-design-profile.json>

# Without a review this returns review_required and missing_fields.
python3 scripts/build_brand_pack_draft.py \
  <reference-design-profile.json> \
  -o <brand-pack-draft.json>

# With an approved review it may produce candidate_ready.
python3 scripts/build_brand_pack_draft.py \
  <reference-design-profile.json> \
  --review <brand-review.json> \
  -o <brand-pack-draft.json>

# Review a repeated reference geometry and make it eligible for catalog merge.
python3 scripts/promote_reference_layout.py \
  <reference-design-profile.json> \
  --review <reference-layout-review.json> \
  -o <layout-promotion.json>

# Build a reviewed semantic template catalog from the analyzed PPTX.
python3 scripts/build_template_slide_catalog.py \
  <reference-profile.json> \
  <template-slide-review.json> \
  -o <template-slide-catalog.json>

# Match renderer-facing semantic slides to reviewed template slides.
python3 scripts/match_template_slides.py \
  <compiled-deck.json> \
  <template-slide-catalog.json> \
  -o <template-match-plan.json>

# Convert safe matches into executor-specific fill operations.
python3 scripts/build_template_execution_plan.py \
  <compiled-deck.json> \
  <template-slide-catalog.json> \
  <template-match-plan.json> \
  -o <template-execution-plan.json>

# Current v1 executor: all-clone, text-only OOXML clone/fill.
python3 scripts/execute_template_clone_text.py \
  <template-execution-plan.json> \
  <output.pptx>
```

Run `validate_reference_deck_analyzer.py` when changing the analyzer/profile derivation logic.
