# Presentation Quality Gates / Repair Reference

Read this reference when validating a deck, handling a compiler diagnostic, or deciding what layer should be repaired.

## QA is layered

Do not collapse presentation QA into one visual-model question.

Recommended gates:

```text
G0 Source Grounding
G1 Narrative
G2 Semantic / Claim-Proof
G3 Contract Integrity
G4 Geometry / Text Fit
G5 Visual Hierarchy
G6 Deck Rhythm / Repetition
G7 Brand Execution
G8 Native File Integrity
G9 Rendered Output
```

## Deterministic checks first

Before asking a visual critic, check what can be computed reliably:

```text
invalid references
proof cycles
missing sources
statistics interval sanity
graph endpoints
slot bounds
slot overlap
reading order
content budget
minimum font constraints
rhythm limits
composition repetition
resolution status
asset fingerprints
OOXML package integrity
```

Visual judging should not be used to discover errors a deterministic check can prove.

## Content budget

Never fix overflow by hidden font shrinking.

Allowed repair strategies:

```text
rewrite
reflow
fallback_variant
split_slide
```

`warning` may proceed to visual QA. `fail` blocks production.

## Deck-level QA

A slide can look acceptable in isolation while the deck is poor.

Inspect:

```text
layout entropy
rhythm distribution
proof diversity
density pacing
visual-anchor frequency
repeated motif frequency
brand coherence
```

Avoid both low variety and random variety.

## Style execution

Do not accept a style declaration just because `brand-pack.json` says it exists.

Check whether the actual contracts/rendered deck execute:

```text
typography
composition family
container policy
chart grammar
image treatment
icon system
whitespace / noise target
language/title style
```

## Repair ownership

Route a failure to the layer that owns the decision.

Examples:

```text
Weak/missing claim
  → narrative

Unsupported / ungrounded evidence
  → proof

Wrong visual expression
  → visual

Repeated layouts / bad pacing
  → deck

Brand mismatch
  → brand

No region fit / text overflow
  → layout

Missing chart series / metric value
  → data resolution

Missing source image
  → asset/source resolution

Generated text not attributable
  → content resolution

OOXML/package failure
  → renderer
```

Do not repair an upstream problem by moving final PowerPoint shapes manually.

## Typed diagnostics

Prefer explicit codes such as:

```text
CONTENT_OVER_BUDGET
PROOF_UNGROUNDED
PROOF_EXPRESSION_MISMATCH
NO_LAYOUT_FIT
BRAND_CONFLICT
DENSITY_CONFLICT
SOURCE_FIDELITY_CONFLICT
DECK_REPETITION
RHYTHM_OVERLOAD
RENDER_OVERFLOW
INVALID_REFERENCE
GRAPH_INTEGRITY
STATISTICS_INVALID
DELIVERY_MISMATCH
```

A diagnostic should include owner and repair strategy.

## Debug render vs production render

QA debug output may display unresolved contracts only if visibly marked.

Production rendering requires:

```text
build_status = render_ready
all unresolved slide promotion_status = verified
```

## Native PPTX QA

At minimum verify:

```text
valid ZIP / OPC package
Content Types present
presentation.xml present
expected slide count
valid relationships/media parts
no renderer exception
```

When an office renderer is available, open/convert the deck as an additional compatibility check.

## Rendered-output QA and visual critic

Rendered-output QA is now a separate gate from OOXML/package QA.

The deterministic raster pass measures:

```text
page count / page size
blank or flat pages
edge activity
page activity / whitespace occupancy
left-right visual balance
background luminance
region activity
adjacent-slide similarity
```

`visual_critic.py` then compares those measurements with the Compiled Deck and Brand Pack. Current actionable critic diagnostics include:

```text
BRAND_CONFLICT
DENSITY_CONFLICT
VISUAL_NOISE
VISUAL_HIERARCHY
REGION_EMPTY
VISUAL_BALANCE
DECK_REPETITION
RHYTHM_OVERLOAD
RENDER_OVERFLOW
```

The critic is intentionally conservative: deterministic render failures are errors; aesthetic/grammar conflicts start as warnings and enter the repair queue.

If an Office renderer is unavailable, return `environment_blocked`. Never claim rendered visual QA passed when no full-deck rasterization occurred.

## Visual repair loop

Use:

```text
Rendered QA
  → Visual Critic
  → Visual Repair Plan
  → repair owner
  → recompile / rerender
  → Critic again
```

The loop records score deltas plus cleared/added diagnostic fingerprints. Stop automatically when:

```text
critic has no actionable diagnostics
score >= configured threshold
no error/fatal diagnostics remain
```

Escalate to `manual_review` when:

```text
maximum iterations reached
or
2 consecutive iterations produce <1 point improvement with the same diagnostics
```

Repair ownership remains strict. The visual loop must not rewrite claims, invent evidence, alter source values, or bypass Resolution/Promotion gates.

Use an independent critic for visual evaluation where possible. Do not let the same generator be the only judge of its own work.
