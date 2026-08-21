# Presentation Workflow Reference

Read this reference when resolving intent, planning narrative, or authoring Semantic Slide IR.

## Start with a Deck Brief

Resolve these before committing to an outline:

```text
Audience
Objective
Decision / ask
Delivery mode
Standalone readability
Evidence fidelity
Language
Slide budget
Brand/design family
```

Delivery mode materially changes density and rhythm:

- `live_stage` → lower density, stronger anchors/breathing/reveal intent;
- `meeting` → decision/evidence balance;
- `readable_deck` → more context and annotations;
- `document` → higher standalone density;
- `classroom` → concept/example/practice rhythm;
- `hybrid` → balance presentation and later reading.

## Narrative before page design

Ask what the audience must believe in sequence.

Useful deck grammars include:

```text
Executive Decision
Consulting Argument
Product Launch
Scientific Research
Business Review
Strategy
Teaching
Story / Brand
```

These are default grammars, not rigid templates. A deck can mix them.

## Semantic slide authoring

A slide is primarily:

```text
Role
Claim
Proof
Context
```

Design dimensions are compiled later.

### Roles

```text
open       establish theme / expectation
orient     tell audience where they are
frame      introduce the model used to interpret what follows
claim      make the memorable assertion
 evidence   show why the claim should be believed
explain    show how something works
compare    evaluate alternatives / differences
explore    expose possibility / scenario / risk space
recommend  state what should be done
decide     request explicit approval/choice
act        owners / roadmap / next steps
transition control cognitive rhythm / section movement
close      leave the final message
reference  sources / appendix / traceability
```

## Claim + Proof discipline

Do not mix proof family with visual expression.

Example:

```yaml
role: evidence
claim: "Deployment time decreased after migration"
proof:
  family: quantitative
  kind: before_after
```

The Visual Planner may later choose metric, slope, chart, or annotated figure.

## Proof modes

Use:

```text
direct      proof reads source evidence directly
synthesis   proof combines other proofs
reference   proof points to an already established result
```

Do not create fake “new evidence” for an executive-summary or decision slide when it only synthesizes earlier proof.

## Continuity

Slides are not independent cards.

Useful continuity relations:

```text
continue
contrast
zoom
resolve
reveal
conclude
branch
return
recommend_from
decision_from
```

Use continuity when an object/option/system should persist across pages.

## Modifiers

Prefer modifiers over adding new top-level roles:

```text
Audience
Delivery
Decision
Time / Benchmark
Uncertainty
Source Fidelity
Abstraction
Stage / Motion Intent
```

## Density and rhythm

Density is not simply “less is better”. High-density consulting/technical evidence pages can be appropriate if hierarchy is strong.

Rhythm beats:

```text
anchor
advance
dense
breathe
pivot
climax
```

Rhythm belongs to the Deck Composer, because a single slide cannot know whether the previous four slides were already dense.

## Anti-patterns

Avoid:

- universal title + bullets;
- repeated cards as the default response to any list;
- one composition across the whole deck;
- every slide being visually unique with no brand coherence;
- topic headings when an assertion headline is available;
- making a transition page dense because “it needs more content”;
- converting evidence IDs into prose without a Content Resolver;
- adding an image just to satisfy a visual quota.
