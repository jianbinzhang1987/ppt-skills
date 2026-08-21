---
name: ppt
description: Create, compile, validate, and render professional PowerPoint presentations using a source-grounded Presentation Design Compiler. Use when the user asks to create a PPT/PPTX, presentation, slide deck, board deck, product launch deck, business review, architecture presentation, academic talk, or when they ask to turn source materials into a branded editable presentation.
---

# PPT — Presentation Design Compiler

Use this skill as the **orchestrator** for presentation creation. Do not treat PowerPoint generation as a one-shot prompt or a coordinate-writing task.

The source of truth is the presentation project contracts. `.pptx` is a build artifact.

## Non-negotiable rules

1. Do not author `x/y/w/h` in Semantic Slide IR.
2. Do not invent source facts, chart values, citations, screenshots, or supporting evidence.
3. Do not treat a Source Registry path as proof that a file exists.
4. Do not treat an image registry path as a render-ready asset; require a resolved Source Snapshot and fingerprint.
5. Do not generate supporting bullets from proof IDs. Evidence references are not display copy.
6. Do not silently shrink text below the Deck Lock / Content Budget constraints.
7. Do not let the renderer select layouts, rewrite content, or infer data mappings.
8. Do not render production PPTX unless the Compiled Deck has `build_status=render_ready`.
9. When a resolver cannot determine a value/summary/asset safely, emit a blocked Resolution Result rather than guessing.
10. Preserve source-fidelity restrictions even when a visually simpler alternative exists.

## Progressive disclosure

Read only the references needed for the current phase.

- Planning / semantic authoring → `references/workflow.md`
- Existing PPT/template/reference analysis → `references/reference-deck.md`
- Brand / visual language → `references/brand-system.md`
- Source/data/content resolution → `references/resolution.md`
- QA / diagnostics / repair → `references/quality-gates.md`
- Compiler boundaries / contracts → `references/compiler-contracts.md`

Do not load every reference by default.

## Workflow

### Phase 1 — Resolve intent before writing slides

Create/derive a Deck Brief first. Determine:

- audience;
- objective (`inform`, `persuade`, `decide`, `teach`, `sell`);
- decision/ask when relevant;
- delivery mode (`live_stage`, `meeting`, `readable_deck`, `document`, `classroom`, `hybrid`);
- evidence fidelity;
- language;
- target slide count;
- brand pack or design family.

Do not begin with “here is a 10-slide outline” until the Deck Brief is coherent.

### Phase 2 — Build the narrative and Semantic Slide IR

For each slide author meaning, not geometry:

```text
Role
Claim
Purpose
Proof refs
Action refs when applicable
Audience/context modifiers
Continuity
```

Keep the top-level role ontology small:

```text
open, orient, frame, claim, evidence, explain, compare,
explore, recommend, decide, act, transition, close, reference
```

### Phase 3 — Build Source / Proof / Action registries

A slide should not contain copied source metadata or duplicated evidence logic.

- Source Registry stores provenance/trust/rights/locator.
- Proof Registry stores what supports a claim and its fidelity/uncertainty.
- Action Registry stores owner/status/due/priority.

Prefer Direct / Synthesis / Reference proofs rather than inventing a new proof for every slide.

### Phase 4 — Analyze reference deck when one is supplied

When the user provides an existing `.pptx`, corporate template, or presentation as design evidence, analyze it before resolving the Brand Pack:

```text
Reference PPTX
→ Reference Deck Profile
→ Reference Design Profile
→ Brand Review
→ reviewed Brand Pack Candidate
```

Do not copy slide content or treat one reference slide's coordinates as universal layout rules. Do not promote a reference-derived Brand Pack until `approve_reference_signals=true` and all required review fields are resolved.

If the user explicitly wants template-preserving output, build a reviewed Template Slide Catalog from real OOXML targets before matching semantic slides. Template matching is separate from execution capability: unmatched slides fall back to the semantic renderer, tied matches require explicit selection, and the current v1 OOXML clone executor only supports all-clone text-only plans.

### Phase 5 — Resolve brand and freeze Deck Lock

Resolve the brand through the canonical Brand Catalog unless the project contains an explicit reviewed local override.

```text
brand alias / exact id / family / use-case constraints
→ scripts/resolve_brand_pack.py
→ exact canonical pack id
→ Project Design Resolver
→ Deck Lock Compiler
```

Do not leave an alias such as `商务蓝` as the production Deck Brief binding; after selection, store the exact canonical pack id/version.

Project design resolution rules:

- local `brand-pack.json` is an explicit reviewed override and must match Deck Brief;
- without a local override, load the exact pack from `catalog/brand-packs/`;
- local `deck-lock.json` is an explicit reviewed override and must match the resolved Brand Pack;
- without a local lock, compile one from Deck Brief + Brand Pack + `deck-lock-policy.json`.

Deck Lock freezes deterministic typography/composition/chart/density/repetition policy. It must not invent slide-specific rhythm beats or narrative pacing.

### Phase 6 — Select visual expressions

The Visual Planner should propose/select expressions from the catalog based on:

```text
role + proof kind + delivery + density + rhythm + brand + source fidelity
```

Do not use “card grid” as a universal fallback.

If no compatible expression exists, fail with `PROOF_EXPRESSION_MISMATCH` rather than inventing a layout.

### Phase 7 — Compile slide regions

Compile selected expression/composition into macro slide regions:

```text
headline
primary
secondary
tertiary
source
```

Only this stage may introduce slide-region geometry.

Expression-internal compilers own geometry *inside* the primary/secondary region.

### Phase 8 — Compile expression internals

Dispatch by expression family to the appropriate compiler:

```text
chart
metric
diagram
timeline
matrix/comparison
asset
message/decision
framework
document
```

Each compiler must preserve semantic bindings and must not invent missing values/copy/assets.

### Phase 9 — Run Content Budget before rendering

Check both semantic text complexity and geometry-based capacity.

- `fail` blocks compilation;
- `warning` proceeds to QA queue;
- `unresolved` belongs to the Resolution Layer.

Fix by rewrite/reflow/alternate archetype/split-slide, not hidden font shrinking.

### Phase 10 — Build the Resolution Plan

Use `scripts/build_resolution_plan_v2.py`.

Current resolution request families include:

```text
chart_series
metric_value
document_content
supporting_summary
asset_binding
```

### Phase 11 — Resolve real sources

Pipeline:

```text
Source Registry
→ Source Adapter
→ Source Snapshot
→ Data / Document / Content / Asset Resolver
→ Resolution Result
→ Promotion Gate
```

Data mappings and semantic drafts must be explicit. Missing mapping/draft/source is a blocked Result, not an invitation to infer.

### Phase 12 — Compile the renderer-facing deck

Use `compile_deck.py`.

A production renderer may consume only:

```text
build_status = render_ready
```

Slides requiring resolution must have `promotion_status=verified` before rendering.

### Phase 13 — Render and QA

Use renderer-neutral debug SVG for geometry inspection first when useful.

- QA mode may preview unresolved contracts with an explicit watermark.
- Production mode must reject unresolved decks.

Then render native PPTX.

After native output, validate package/file integrity and run rendered-output QA before declaring the deck finished.

## Commands

From repository root:

```bash
# Fast compiler / ontology / contract regression
python3 scripts/regression.py

# Source / resolver / promotion regression
python3 scripts/regression_resolution.py

# Heavy rendering regression, including cross-theme compilation
python3 scripts/regression_rendering.py

# Reference/template/brand-catalog regression
python3 scripts/regression_reference.py

# Readiness inspection
python3 scripts/render_readiness.py

# Resolve / preview / compare reusable Brand Packs
python3 scripts/resolve_brand_pack.py --pack-ref "商务蓝"
python3 scripts/build_theme_preview.py "商务蓝" --deck-brief <deck-brief.json>
python3 scripts/compare_themes.py "商务蓝" "政务红" "科技绿" --deck-brief <deck-brief.json>
python3 scripts/project_design.py <fixture-or-project>
python3 scripts/compile_deck_lock.py <deck-brief.json> <brand-pack.json> -o <deck-lock.json>

# Analyze an existing reference/template deck
python3 scripts/analyze_reference_deck.py <reference.pptx> -o <reference-profile.json>
python3 scripts/derive_reference_design_profile.py <reference-profile.json> -o <reference-design-profile.json>
python3 scripts/build_brand_pack_draft.py <reference-design-profile.json> --review <brand-review.json> -o <brand-pack-draft.json>
python3 scripts/promote_reference_layout.py <reference-design-profile.json> --review <reference-layout-review.json> -o <layout-promotion.json>
python3 scripts/build_template_slide_catalog.py <reference-profile.json> <template-slide-review.json> -o <template-slide-catalog.json>
python3 scripts/match_template_slides.py <compiled-deck.json> <template-slide-catalog.json> -o <template-match-plan.json>
python3 scripts/build_template_execution_plan.py <compiled-deck.json> <template-slide-catalog.json> <template-match-plan.json> -o <template-execution-plan.json>
python3 scripts/execute_template_clone_text.py <template-execution-plan.json> <output.pptx>

# Resolution plan
python3 scripts/build_resolution_plan_v2.py <fixture-or-project>

# Resolve sources/mappings/drafts
python3 scripts/run_resolution.py <fixture-or-project> \
  --source-root <source-root> \
  --mapping-dir <mapping-dir> \
  --draft-dir <draft-dir>

# Compile renderer-facing deck
python3 scripts/compile_deck.py <fixture-or-project> --results <results.json>

# QA SVG preview
python3 scripts/render_compiled_debug.py <fixture-or-project> \
  --results <results.json> --output <dir>

# Native PPTX backend
node scripts/render_pptx.js <compiled-deck.json> <brand-pack.json> <output.pptx>

# Rendered visual critic / repair loop
python3 scripts/visual_critic.py <output.pptx> <compiled-deck.json> <brand-pack.json> -o <critic.json>
python3 scripts/visual_repair_loop.py <critic.json> --state-output <repair-state.json> --plan-output <repair-plan.json>
```

## Completion criteria

Do not consider a presentation complete merely because a `.pptx` file exists.

Minimum completion criteria:

- semantic/proof/source references valid;
- brand/deck lock valid;
- expression/layout contracts valid;
- no content-budget failures;
- all required source/data/content/asset resolutions verified;
- Compiled Deck is `render_ready`;
- native PPTX package passes integrity checks;
- rendered-output QA has no blocking issues;
- final deck remains editable where editability is required.

When QA finds an issue, repair the owning layer and rebuild. Avoid manual one-off shape dragging in the final `.pptx` unless the user explicitly requests direct editing of an existing external deck.
