# 0006. Apply corrections at read time

- **Status:** Accepted
- **Date:** 2026-12-17

## Context

My corrections to a place (hide it, reclassify it, change its category or fast-food flag) live in `PlaceCorrection`, in the personal app. Places themselves are pipeline output, rebuilt every FAA cycle, and the `classify` step rewrites every place's class on each rebuild and whenever I mark a ramp ([ADR 0003](0003-reference-pipeline-data-by-stable-keys.md) covers how personal data refers to places across rebuilds).

The map and list need each place's values with my corrections applied.

## Decision

We will keep pipeline values and corrections apart, and combine them when reading. Place rows always hold what the pipeline computed. `Place.objects.with_corrections()` joins each place to its correction and annotates the effective classification, category and fast-food flag, plus the reason it's hidden; `Place.objects.shown()` leaves hidden places out.

After a rebuild, the pipeline only re-links corrections to the new place rows. A place has at most one correction (a database constraint), so the join never multiplies rows.

## Alternatives considered

- **Write corrections into the place rows after each rebuild:** reads would be a plain table, but the pipeline's own value would be overwritten. Deleting a correction couldn't restore it without re-running the pipeline, or a second set of columns holding the originals. Every step that writes places (classify, marking a ramp) would also have to remember to reapply corrections afterwards, or it would silently undo them.

## Consequences

- Deleting or changing a correction takes effect immediately, with no pipeline run.
- Code that shows places must use `with_corrections()` or `shown()` and read the `effective_*` fields. Reading `classification` directly gives the pipeline's value.
- Filtering or sorting by a corrected value means filtering on the annotation, which costs a join. With one person's corrections, that's cheap.
