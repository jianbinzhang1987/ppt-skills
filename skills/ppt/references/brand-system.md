# Brand / Design System Reference

Read this reference when selecting or creating a Brand Pack and Deck Lock.

## Theme is not palette

Do not model a presentation style as only:

```text
primary color
secondary color
font
```

A usable presentation Brand Pack includes at least:

```text
Identity
Visual tokens
Visual grammar
Data-visualization grammar
Imagery grammar
Iconography
Language / writing grammar
```

## Canonical Brand Catalog

Reusable themes should live in the system Brand Catalog, not be copied into every project by default.

```text
catalog/brand-pack-catalog.json
catalog/brand-packs/<pack-id>.json
```

Resolve an exact canonical pack before compiling a deck:

```text
alias / family / use-case / delivery constraints
→ Brand Catalog Resolver
→ exact pack id
→ Project Design Resolver
→ Deck Lock Compiler
```

If multiple active packs satisfy the hard constraints, stop at `selection_required`. Do not rank two plausible brand systems by subjective aesthetic score and silently choose one.

Before final selection, use Theme Preview / Theme Comparison when the user is choosing among multiple plausible packs. Compare concrete signals such as palette, whitespace, asymmetry, card usage, metric scale, composition priority, and chart grammar. If a Deck Brief is available, include the compiled Deck Lock preview so the comparison reflects the actual delivery mode rather than only static theme metadata.

Current generic scenario packs such as `business_blue_v1`, `government_red_v1`, and `technology_green_v1` are reusable design families; they must not be represented as official Google/Tencent/Alibaba/government brand guidelines.

A project-level `brand-pack.json` is an explicit reviewed override. If it exists, it must match the Deck Brief's exact brand binding. Otherwise resolve the canonical pack from the Catalog.

## Reference evidence is not an approved Brand Pack

When a Brand Pack is derived from an existing PPTX, use the controlled review pipeline:

```text
Reference Deck Profile
→ Reference Design Profile
→ Brand Review
→ Brand Pack Candidate
→ approval / storage
→ Deck Lock
```

Only high/medium-confidence signals such as theme font families, candidate colors, background tendency, whitespace, and visual-noise signals may be inherited automatically **after** `approve_reference_signals=true`.

Never infer these silently from OOXML alone:

```text
logo policy
font weights
spacing / radius / shadows
composition semantics
container policy
hierarchy
chart/table/diagram grammar
photography / generated-image rules
iconography
language tone / title-writing grammar
```

An explicit review override always wins over a reference signal. If a required signal is unavailable and no override is supplied, keep the Brand Pack draft in `review_required` instead of filling a generic default.

## Brand Pack vs Deck Lock

### Brand Pack

Reusable system-wide possibilities:

- logos and logo policy;
- color roles;
- type families/weights;
- spacing/radius/shadow policy;
- composition preferences;
- whitespace/noise policy;
- chart/table/diagram treatment;
- photography / generated-image rules;
- icon system;
- title and tone guidance.

### Deck Lock

The resolved choices for one presentation:

```text
selected design family + variant
canvas mode
title system
body density
composition preferences
container/card usage
chart system
imagery level
icon usage
source policy
rhythm constraints
repetition limits
```

Long decks should read Deck Lock instead of re-deciding style page by page.

The Deck Lock may be a reviewed project override or compiled deterministically from:

```text
Deck Brief + canonical Brand Pack + Deck Lock Policy
```

The compiler freezes only deterministic design policy. It must not invent deck-specific rhythm beats, photography volume, or narrative pacing. Those belong to Deck Composer / Narrative planning.

System-level values such as delivery-mode minimum body size, dense-page limits, whitespace-to-density mapping, and legend behavior live in `catalog/deck-lock-policy.json` rather than being hard-coded in prompts.

## Visual grammar examples

### Executive consulting

Typical tendencies:

```text
assertion headlines
medium whitespace
low card usage
strong evidence area
direct chart labels
minimal gridlines
limited photography
controlled layout diversity
```

### Live product launch

Typical tendencies:

```text
very high whitespace
low copy density
full-bleed / center-stage hero compositions
large metrics
strong product imagery
more anchors / pivots / breathing pages
stage reveal intent
```

### Government formal

Typical tendencies:

```text
higher symmetry
formal hierarchy
restrained decoration
documentary imagery
minimal icon use
low visual noise
```

These are grammars, not rigid visual templates.

## Data visualization

Brand policy should specify more than colors:

```text
palette mode
legend vs direct label
gridline policy
number formatting
highlight behavior
uncertainty presentation
table rules
process/diagram line/arrow semantics
```

Never make a factual chart into a generated image just to make it more “on brand.”

## Imagery

Define:

```text
preferred photography style
forbidden stock-image clichés
crop policy
image treatment
generated-image roles
forbidden generated-image roles
```

Generated imagery can be appropriate for atmosphere, concepts, and hero art. It is not appropriate for screenshots, source figures, factual charts, or documentary evidence.

## Writing grammar

Brand consistency also means language consistency.

Specify:

```text
tone
title style
terminology
forbidden buzzwords
number formatting
maximum headline length preferences
```

## Controlled diversity

The deck should avoid both extremes:

```text
LOW VARIETY        same cards/layout repeatedly
EXCESSIVE VARIETY  every slide behaves like a different brand
```

Aim for brand coherence × composition diversity.

Region/layout variety belongs to the Deck Composer and Layout Selector, not random per-page styling.

## Visual Planner Policy

Brand must affect composition beyond color, but it must not override semantic suitability.

The Visual Planner policy uses:

```text
preferred composition order
asymmetry target
whitespace target
discouraged families
semantic candidate constraints
```

Brand preference is a weighted input, not an unconditional override. A composition that requires atmosphere/evidence must declare that requirement in the Expression Catalog; the planner may not select it if the required visual support is unavailable.
