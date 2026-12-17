# Decision records

Architecture decision records (ADRs) for FoodFlights. Each one captures a long-term decision, the context it was made in, and why: the reasoning that git history and the code alone won't show.

## When to write one

Write an ADR for a decision that:

- is costly to reverse (stack, data model, hosting, data sources, sync approach), or
- someone would otherwise re-question later ("why don't we just use X?"), or
- depends on context that isn't visible in the code (a licence restriction, a finding from an experiment, a constraint of the home cluster).

Small, easily reversed choices don't need one; a commit message is enough.

## How to write one

1. Copy [template.md](template.md) to `NNNN-short-title.md`, using the next free number (four digits, never reused).
2. Fill it in. Keep it short: a reader should get the decision and its reasons in a minute or two.
3. Add it to the index below.

ADRs are records of a decision at a point in time, so once accepted, their body isn't rewritten. To change a decision, write a new ADR and set the old one's status to `Superseded by [NNNN](NNNN-title.md)`. Fixing typos or adding links is fine.

### Statuses

- **Proposed**: under consideration, not yet acted on
- **Accepted**: in effect
- **Rejected**: considered and turned down (kept so the reasoning isn't lost)
- **Deprecated**: no longer relevant, with nothing replacing it
- **Superseded by NNNN**: replaced by a later ADR

## Index

| # | Title | Status |
|---|---|---|
| [0001](0001-record-architecture-decisions.md) | Record architecture decisions | Accepted |
| [0002](0002-use-postgresql-with-postgis.md) | Use PostgreSQL with PostGIS | Accepted |
| [0003](0003-reference-pipeline-data-by-stable-keys.md) | Reference pipeline data by stable keys, not cascading foreign keys | Accepted |
| [0004](0004-use-overture-for-osm-airport-data.md) | Use Overture, not Overpass, for OSM airport data | Accepted |
| [0005](0005-use-overpass-for-osm-restaurants.md) | Use Overpass for OSM restaurants, queried around airports | Accepted |
| [0006](0006-apply-corrections-at-read-time.md) | Apply corrections at read time | Accepted |
