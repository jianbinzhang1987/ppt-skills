# ppt-skills

A research-driven **Presentation Design Compiler** for generating reliable, editable presentations without asking an LLM to hand-author PowerPoint coordinates.

The project began as a survey of public PPT / presentation agent skills and evolved into a compiler architecture that separates:

- intent and narrative;
- evidence and provenance;
- presentation semantics;
- brand/design grammar;
- expression selection;
- slide-region layout;
- expression-internal geometry;
- source/data/content resolution;
- rendering;
- QA and repair ownership.

The core rule is simple:

> Meaning is authored upstream. Geometry is compiled downstream. Renderers execute contracts; they do not invent content, data, or design decisions.

---

## Architecture

```text
User request / source material
        ↓
Deck Brief
        ↓
Semantic Slide IR
        ↓
Source / Proof / Action Registries
        ↓
Brand Catalog / reviewed project override
        ↓
Project Design Resolver
        ↓
Canonical Brand Pack
        ↓
Deck Lock Compiler / reviewed lock override
        ↓
Ontology compatibility
        ↓
Expression Catalog + Selector
        ↓
Region Layout Compiler
        ↓
Expression-Internal Compilers
        ↓
Content Budget / Text-Fit Gate
        ↓
Render Readiness
        ↓
Resolution Plan v2
        ↓
Source Registry
        ↓
Source Adapter → Source Snapshot
        ↓
Data / Document / Content / Asset Resolvers
        ↓
Resolution Result
        ↓
Promotion Gate
        ↓
Compiled Deck
        ↓
Renderer-neutral SVG QA preview
        ↓
Native PPTX backend
        ↓
Rendered-output QA / repair
```

### Determinism funnel

The system intentionally becomes less ambiguous as work progresses:

```text
Intent / Narrative       creative, probabilistic
Proof planning           evidence-constrained
Expression selection     scored / rule-constrained
Deck Lock                frozen design decisions
Region layout            deterministic
Internal contracts       deterministic
Resolution               explicit source-bound contracts
Promotion                hard verification gate
Native renderer          execution only
```

---

## Architectural invariants

1. **Semantic Slide IR never contains `x/y/w/h`.**
2. **Proof is independent from Slide** and may be reused by many slides.
3. **Source is independent from Proof** and carries provenance / rights / trust.
4. **Actions are independent objects** with owner/status/due fields.
5. **Brand Pack is reusable; Deck Lock is per-deck.** Canonical reusable packs live in the Brand Catalog; project files are optional reviewed overrides.
6. **Renderer never makes narrative or design decisions.**
7. Overflow causes rewrite/reflow/fallback/split/fail — **never silent font shrinking**.
8. Card is a container treatment, not an information architecture.
9. Rhythm and layout diversity are deck-level compiler concerns.
10. Source fidelity can override aesthetic simplification.
11. Slide-region geometry and expression-internal geometry are separate layers.
12. A compiler may fail explicitly rather than inventing a value, layout, citation, or support point.
13. **Evidence Reference ≠ Supporting Copy.**
14. **Source Registry entry ≠ Source Snapshot.**
15. **An image path in the registry is not a resolved visual asset.** Asset files must be fingerprinted before promotion.
16. An unresolved contract may be shown in QA preview, but **production rendering requires `build_status=render_ready`.**

---

## Presentation ontology

### Roles

```text
open
orient
frame
claim
evidence
explain
compare
explore
recommend
decide
act
transition
close
reference
```

Five deliberately different fixture types did not require adding more top-level roles.

### Proof families

```text
quantitative
relational
temporal
structural
documentary
experiential
```

Proofs may also carry:

- benchmark/time context;
- uncertainty/scenarios;
- statistics and confidence intervals;
- graph entities + relationships;
- temporal items;
- comparison dimensions/items;
- risk axes/items;
- framework items;
- abstraction level;
- source-fidelity transform policies.

### Composition families

```text
center_stage
dominant_visual
split
balanced
asymmetric_split
sequence
grid
matrix
radial
layered
editorial
full_bleed
```

### Rhythm beats

```text
anchor
advance
dense
breathe
pivot
climax
```

---

## Core schemas

### Authoring / semantic contracts

- `schemas/deck-brief.schema.json`
- `schemas/source.schema.json`
- `schemas/proof.schema.json`
- `schemas/action.schema.json`
- `schemas/slide-ir.schema.json`
- `schemas/brand-pack.schema.json`
- `schemas/brand-pack-catalog.schema.json`
- `schemas/brand-pack-selection.schema.json`
- `schemas/deck-lock.schema.json`
- `schemas/deck-lock-policy.schema.json`
- `schemas/visual-planner-policy.schema.json`
- `schemas/theme-preview-manifest.schema.json`
- `schemas/theme-comparison.schema.json`

### Compiler contracts

- `schemas/expression-candidate.schema.json`
- `schemas/compile-diagnostic.schema.json`
- `schemas/expression-catalog.schema.json`
- `schemas/region-layout-catalog.schema.json`
- `schemas/region-layout-contract.schema.json`
- `schemas/content-budget.schema.json`
- `schemas/compiled-deck.schema.json`

`schemas/layout-contract.schema.json` is retained as the earlier fine-grained gold/reference format. Current v0.2 architecture separates slide regions from expression-internal geometry.

### Expression-internal contracts

- `schemas/chart-contract.schema.json`
- `schemas/diagram-contract.schema.json`
- `schemas/timeline-contract.schema.json`
- `schemas/matrix-contract.schema.json`
- `schemas/asset-contract.schema.json`
- `schemas/metric-contract.schema.json`
- `schemas/message-contract.schema.json`
- `schemas/framework-contract.schema.json`
- `schemas/document-contract.schema.json`

### Resolution contracts

- `schemas/resolution-request.schema.json`
- `schemas/resolution-result.schema.json`
- `schemas/source-snapshot.schema.json`
- `schemas/data-mapping.schema.json`
- `schemas/content-draft.schema.json`

---

## Fixture corpus

Every fixture contains 10 slides and compiles through the same ontology.

| Fixture | Primary pressure test |
| --- | --- |
| `ceo-strategy` | board decision, synthesis/reference proofs, dense evidence |
| `product-launch` | live stage, reveal, full bleed, hero assets, low-density rhythm |
| `quarterly-business-review` | time, benchmark, variance, forecast, actions/owners/status |
| `software-architecture` | graph semantics, C4 abstraction, progressive disclosure |
| `academic-research` | source fidelity, source figures, citations, statistics, uncertainty |

The corpus has 50 slides total.

---

## Brand Catalog, Project Design, and themes

Reusable design systems are canonical catalog entries rather than per-project copied files:

```text
catalog/brand-pack-catalog.json
catalog/brand-packs/*.json
catalog/deck-lock-policy.json
catalog/visual-planner-policy.json
```

Current active Brand Packs include five fixture-validated systems plus three generic curated scenario families:

```text
executive_consulting_v1
operating_review_v1
academic_research_v1
technology_architecture_v1
product_launch_dark_v1
business_blue_v1       # 商务蓝
government_red_v1      # 政务红
technology_green_v1    # 科技绿
```

The three generic scenario families are **not** representations of any company's or government's official visual identity.

Production resolution is:

```text
Brand query / alias
→ Brand Catalog Resolver
→ exact canonical pack id
→ Project Design Resolver
→ Deck Lock Compiler
→ Visual Planner
```

A project may contain `brand-pack.json` and/or `deck-lock.json` only as explicit reviewed overrides. If absent, the resolver loads the canonical Brand Pack and compiles the Deck Lock from `Deck Brief + Brand Pack + Deck Lock Policy`. Conflicting overrides are rejected.

Theme selection is explainable before rendering:

```bash
python3 scripts/resolve_brand_pack.py --pack-ref "商务蓝"
python3 scripts/build_theme_preview.py "商务蓝" --deck-brief fixtures/ceo-strategy/deck-brief.json
python3 scripts/compare_themes.py "商务蓝" "政务红" "科技绿" --deck-brief fixtures/ceo-strategy/deck-brief.json
```

The three-theme cross-compile regression removes local Brand Pack / Deck Lock files, resolves everything from the Catalog, recompiles the same semantic CEO Strategy deck, and requires all three themes to produce distinct Deck Lock and composition signatures while keeping Content Budget at zero failures.

---

## Expression selection

`catalog/expression-catalog.json` currently contains reusable expression archetypes with fixture-specific aliases retained only for regression comparison.

Selector inputs include:

```text
role
proof family / kind
preferred expression hints
delivery mode
rhythm
density
brand family
previous composition
source-fidelity needs
stage intent
```

The selector is deterministic: no model call is needed for the current prototype.

Useful commands:

```bash
python3 scripts/evaluate_selector.py
python3 scripts/evaluate_selector_cases.py
python3 scripts/validate_catalog.py
```

The holdout cases are structural counterfactual tests; they are not a claim of real-world 100% generalization.

---

## Region layout compiler

The original 50 fixture-specific slide variants were reduced to a small set of macro region archetypes.

Examples:

```text
center-stage-message
center-stage-proof
center-stage-decision
dominant-visual-rail
asymmetric-split-visual
editorial-open
full-bleed-stage
layered-diagram
matrix-with-rail
sequence-with-support
split-two-pane
split-explain-wide
```

A region contract typically contains semantic areas such as:

```text
headline
primary
secondary
tertiary
source
```

Chart / Diagram / Timeline / Matrix compilers own geometry *inside* those regions.

Validate:

```bash
python3 scripts/validate_region_layouts.py
```

---

## Expression-internal compilers

Current prototypes:

```text
Chart Compiler
Diagram Compiler
Timeline Compiler
Matrix / Comparison Compiler
Visual Asset Compiler
Metric Compiler
Message / Decision Compiler
Framework Compiler
Document Contract Compiler
```

Validate independently:

```bash
python3 scripts/validate_charts.py
python3 scripts/validate_diagrams.py
python3 scripts/validate_timelines.py
python3 scripts/validate_matrices.py
python3 scripts/validate_assets.py
python3 scripts/validate_metrics.py
python3 scripts/validate_messages.py
python3 scripts/validate_frameworks.py
python3 scripts/validate_documents.py
```

---

## Content Budget / text-fit gate

`estimate_content_budget.py` performs two layers of checks:

1. **Semantic budget** — CJK/Latin weighted character complexity.
2. **Geometry budget** — normalized region geometry + 16:9 proxy canvas + minimum allowed font size + line-height estimate.

It checks editable text including:

- headline;
- purpose;
- decision asks;
- actions;
- framework labels/descriptions;
- diagram node labels;
- timeline labels;
- matrix labels;
- chart annotations;
- metric support labels.

A warning does not block compilation. A fail does.

The system never fixes overflow by silently shrinking below the design contract.

```bash
python3 scripts/estimate_content_budget.py
python3 scripts/validate_content_budget.py
```

---

## Render readiness

Render readiness is intentionally separate from “the layout compiler succeeded.”

A slide may have a complete internal contract but still require source/data/content resolution.

After strict asset gating, unresolved categories include:

```text
chart_series       real series values still required
metric_value       real hero value still required
document_content   real source text/citations still required
supporting_summary reviewed support copy still required
asset_binding      real image path + fingerprint still required
```

Inspect:

```bash
python3 scripts/render_readiness.py
```

---

## Resolution Plan v2

Production paths use:

```text
scripts/build_resolution_plan_v2.py
```

The 50-slide fixture corpus currently produces 18 resolution requests:

```text
chart_series         10
metric_value          1
document_content      2
supporting_summary    1
asset_binding         4
```

Validate:

```bash
python3 scripts/validate_resolution_plan.py
```

---

## Source Adapter / Source Snapshot

`source_resolver.py` converts Source Registry entries into immutable raw snapshots.

Implemented local adapters:

### Workbook

Uses `openpyxl` and preserves:

- cell address;
- cached value;
- formula;
- explicit sheet/range locator.

It does **not** infer chart x/y/series semantics.

### DOCX

Uses `python-docx` and preserves:

- deterministic section/anchor text;
- raw table cells.

### PDF

Uses system `pdftotext` when available.

It extracts page text only; it does not use OCR or infer values from a chart image.

### Image

Preserves:

- exact path;
- SHA-256;
- size;
- rights/trust metadata.

Missing sources, bad locators, unsupported types, or unreadable files produce a valid **blocked Source Snapshot** rather than fabricated content.

Validate:

```bash
python3 scripts/validate_source_resolver.py
python3 scripts/validate_asset_resolver.py
```

---

## Data Resolver

The Data Resolver never guesses spreadsheet column meaning.

A `Data Mapping Contract` must explicitly bind:

```text
request_id
source_ref
snapshot_id
snapshot_sha256
```

Then either:

```text
metric_cell
  value cell
  optional unit / label / benchmark cells
```

or:

```text
chart_table
  category column
  row range
  explicit series value columns
  optional lower/upper uncertainty columns
```

Stale snapshot fingerprints, formula cells without cached values, nonnumeric values, missing uncertainty, or bad locators become blocked Results.

```bash
python3 scripts/validate_data_resolver.py
```

---

## Document / Content Resolver

Document resolution deliberately separates extraction from semantic writing.

### Deterministic document resolver

May resolve:

- citations;
- source locators.

### Content draft path

Semantic summaries require `schemas/content-draft.schema.json` and an independent review.

A reviewed draft records:

```text
author
reviewer
reviewer type
no_invention=true
source_semantics_preserved=true
evidence_checked=true
```

The author and reviewer must be different identities.

Supporting summary items must cite specific allowed Proofs and Sources. Synthesis-proof closure is expanded so summary items can point to leaf evidence rather than only a top-level synthesis proof.

```bash
python3 scripts/validate_document_resolver.py
python3 scripts/validate_document_summary_resolver.py
python3 scripts/validate_content_resolver.py
```

---

## Asset Resolver

A registry image path is **not** render-ready.

The Asset Resolver requires a resolved image Source Snapshot and promotes only:

```text
source_ref
real file path
source_type=image
SHA-256 fingerprint
size
rights / attribution policy
```

Missing files, blocked snapshots, or non-image snapshots remain blocked.

```bash
python3 scripts/validate_asset_resolver.py
```

---

## Resolution Result + Promotion Gate

Resolution Result can be:

```text
resolved
blocked
```

Promotion validates:

- request/deck/slide/type identity;
- source/proof subset rules;
- lineage;
- strict-value verification;
- required uncertainty preservation;
- citation verification;
- source-summary coverage;
- supporting-summary evidence attribution;
- asset fingerprint/path binding.

Resolved content never mutates the original semantic/internal contract. The compiled deck stores the original contract and verified resolution result separately for auditability.

```bash
python3 scripts/validate_resolution_results.py
python3 scripts/validate_compiled_decks.py
python3 scripts/validate_compiled_deck_promotion.py
```

---

## Resolution Runner

`run_resolution.py` is the production resolution orchestrator.

It performs:

```text
Resolution Plan v2
→ Source Snapshots
→ lookup mappings/<request-id>.json
→ lookup drafts/<request-id>.json
→ Data / Document / Content / Asset Resolver
→ Promotion-compatible Results
```

Missing Mapping or Draft does not trigger inference. It returns a blocked Result.

```bash
python3 scripts/validate_resolution_runner.py
python3 scripts/regression_resolution.py
```

---

## Compiled Deck

`compile_deck.py` is the single renderer-facing package.

Per slide it stores:

```text
semantic identity
expression
region layout
internal expression contract
content budget
readiness
promotion_status
resolution request IDs
resolution result IDs
```

Promotion states:

```text
not_required
pending
verified
blocked
```

Deck build states:

```text
resolution_required
render_ready
failed
```

A production renderer may consume only `render_ready` decks.

---

## Renderer-neutral SVG debug preview

`render_compiled_debug.py` provides visual geometry inspection before native PowerPoint output.

Two modes:

### QA mode

Allows unresolved contracts but marks them visibly:

```text
UNRESOLVED · QA PREVIEW
```

### Production mode

Refuses any deck that is not `render_ready`.

```bash
python3 scripts/validate_debug_renderer.py
```

---

## Native PPTX backend

`scripts/render_pptx.js` is the first native PowerPoint backend.

It uses `pptxgenjs` and consumes only a `render_ready` Compiled Deck.

Current backend translates compiled contracts into native:

- editable text boxes;
- charts;
- shapes/lines;
- diagrams;
- timelines;
- comparison/risk matrices;
- framework items;
- tables;
- metric pages;
- real source-bound images;
- document/citation text.

It does **not**:

- select layouts;
- invent data;
- generate supporting copy;
- trust unresolved asset paths;
- silently shrink text to bypass Content Budget.

Native validation includes:

- `.pptx` ZIP/CRC validation;
- required OOXML package parts;
- slide part count;
- optional LibreOffice open/convert check when LibreOffice is available.

```bash
python3 scripts/validate_native_pptx.py
python3 scripts/validate_native_pptx_all.py
```

---

## End-to-end tests

`validate_end_to_end_product_launch.py` is the first source-to-render test that does **not** inject synthetic Resolution Results.

It creates temporary real:

- Excel workbooks;
- PNG visual assets;
- Source Snapshots;
- explicit Data Mapping files;

Then runs:

```text
Resolution Plan v2
→ Source Adapter
→ Data + Asset Resolvers
→ Resolution Results
→ Promotion Gate
→ render_ready Compiled Deck
→ production SVG debug render
```

The Native PPTX tests then exercise the same compiler contracts through the PowerPoint backend.

---

## Regression suites

### Compiler / ontology / contract regression

```bash
python3 scripts/regression.py
```

### Resolution / promotion regression

```bash
python3 scripts/regression_resolution.py
```

### Reference / template / brand regression

```bash
python3 scripts/regression_reference.py
```

### Rendering regression

```bash
python3 scripts/regression_rendering.py
```

Run the relevant suites after every compiler/policy change, and run all four before treating a release candidate as production-ready.

---

## Current implementation boundary

The project now has working prototypes for:

```text
semantic contracts
proof/source/action registries
canonical Brand Catalog + conservative selector
Project Design Resolver
Deck Lock Compiler + versioned design policies
Theme Preview / Theme Comparison
reference PPTX analyzer + Reference Design Profile
reviewed Brand Pack derivation
reference-layout promotion gate
expression selection
region layout
expression-internal compilation
content-budget feedback
source snapshots
explicit spreadsheet data mapping
asset fingerprint resolution
document/content reviewed resolution
promotion state machine
compiled deck
SVG QA preview
native editable PPTX generation
rendered-output QA adapter
Visual Critic
Repair Planner + convergence loop
thin Agent Skill orchestrator with progressive disclosure
```

Current real boundaries are narrower and more concrete:

1. **Office raster environment.** Rendered-output QA is implemented, but this local macOS environment has no LibreOffice/soffice. Real PPTX→PDF→PNG visual QA therefore reports `environment_blocked` here; CI or another machine needs a deterministic Office renderer.
2. **Repair execution.** Visual diagnostics, ownership routing, repair plans, and convergence state exist, but there is no general Repair Executor yet. Repair actions remain `automatic=false` until source-of-truth mutations are implemented safely.
3. **Template clone/fill production mode.** Existing PPTX analysis, design-profile extraction, and layout promotion exist, but the renderer does not yet safely clone and fill a selected source slide while preserving its master/layout/OOXML relationships.
4. **External quality benchmark.** The current corpus and holdouts protect internal architectural behavior. They do not replace expert review or a broader human-designed presentation benchmark.
5. **Delivery layer.** Speaker notes, timing, reveal sequencing, and presenter pacing are not yet first-class compiled contracts.
6. **Generated hero imagery.** Brand policy can authorize atmosphere/hero-background roles, but a fully provenance-tracked generated-image production pipeline is not yet integrated into the normal resolver flow.

The next architecture priority is **template clone/fill matching with explicit compatibility and fallback gates**, because it completes the enterprise workflow where a company already has a strong PowerPoint template. The semantic renderer remains the fallback when no reference slide safely fits.

The goal is not “generate a PowerPoint file.”

The goal is:

> **compile a source-grounded, brand-consistent, editable presentation whose design decisions are explicit, testable, and repairable.**
