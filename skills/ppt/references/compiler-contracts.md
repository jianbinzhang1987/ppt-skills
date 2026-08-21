# Compiler Contract Reference

Read this reference when changing schemas, compiler boundaries, renderer APIs, or debugging ownership between layers.

## Frontend / middle-end / backend split

```text
Frontend
  Intent Resolver
  Narrative Planner
  Source / Proof / Action authoring
  Semantic Slide IR

Middle-end
  Ontology rules
  Expression Selector
  Deck Composer
  Brand Compiler
  Region Layout Compiler
  Expression-Internal Compilers
  Content Budget
  Resolution Plan
  Promotion Gate

Backend
  Renderer-neutral debug output
  Native PPTX renderer
  Future template/SVG renderers
```

## Authoring objects

### Deck Brief

Owns:

```text
audience
objective
decision
delivery mode
evidence policy
slide budget
brand ref
```

### Semantic Slide IR

Owns:

```text
role
claim
purpose
proof refs
action refs
context modifiers
continuity
stage intent
```

Must not own coordinates or final composition.

### Proof Registry

Owns evidence semantics:

```text
mode
family/kind
source refs
evidence refs
data semantics
benchmark/time
uncertainty
statistics
graph structure
comparison/risk/framework models
fidelity/editability
preferred expressions
```

### Source Registry

Owns provenance metadata, not resolved bytes/content.

## Brand objects

### Brand Pack

Reusable allowed visual/language system.

### Deck Lock

Resolved/frozen design choices for one deck.

Do not let individual slides re-resolve Brand Pack policy.

## Visual planning objects

### Expression Candidate

A scored proposal before final selection.

Typical dimensions:

```text
semantic fit
content fit
brand fit
density fit
rhythm fit
diversity fit
editability fit
rendering risk
```

### Region Layout Contract

Owns macro slide geometry only.

Typical regions:

```text
headline
primary
secondary
tertiary
source
```

### Internal Expression Contract

Owns geometry/semantics inside a slide region.

Examples:

```text
Chart Contract
Diagram Contract
Timeline Contract
Matrix Contract
Metric Contract
Asset Contract
Message Contract
Framework Contract
Document Contract
```

Adding a new chart type should not require adding a new slide layout archetype unless the macro composition really changes.

## Resolution objects

### Resolution Request

Describes what the compiled contract still needs before rendering.

### Source Snapshot

Immutable evidence of what source artifact was actually read.

### Data Mapping

Explicit mapping from a source table/cells to metric/chart semantics. Bound to Snapshot hash.

### Content Draft

Evidence-attributed semantic writing pending/including independent review.

### Resolution Result

Resolved or blocked outcome with lineage and verification.

### Promotion Gate

Determines whether the Result is trusted enough to unlock rendering.

## Compiled Deck

The renderer-facing package.

Each slide should include:

```text
semantic identity
selected expression
region layout
internal contract
content budget
readiness
promotion status
resolution request/result IDs
```

Do not mutate upstream contracts to “apply” resolution results. Keep original contract + verified result separately for traceability.

## Renderer contract

A renderer may:

```text
translate normalized geometry to output units
create native text/chart/shape/image objects
apply resolved Brand tokens
bind verified Resolution Results
write package/output format
```

A renderer may not:

```text
change claims
choose new expressions
move to a different composition because it looks better
infer spreadsheet columns
invent missing data
summarize source documents
replace missing documentary images with generated art
shrink text below design constraints
```

If renderer execution exposes a design problem, emit a diagnostic back to the owning compiler layer and rebuild.

## Backward-compatible evolution

Prefer adding orthogonal semantic objects over adding scenario-specific slide types.

Good additions discovered during fixture stress tests included:

```text
Action Registry
Proof graph entities/relationships
Proof statistics
Proof comparison/risk/framework models
Source Snapshot
Asset Resolution
```

Avoid `slide_type` proliferation such as:

```text
ceo_slide
qbr_slide
architecture_slide
academic_slide
```

The same ontology should describe them through orthogonal role/proof/context/design dimensions.
