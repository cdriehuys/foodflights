# 0004. Use Overture, not Overpass, for OSM airport data

- **Status:** Accepted
- **Date:** 2026-12-17

## Context

Classification needs each airport's boundary (to tell on-field from walkable) and its ramp (to measure walking distance). Both come from OpenStreetMap: `aeroway=aerodrome` areas for boundaries, and aprons and terminals for ramps.

The [data-quality experiment](../../experiments/data-quality/README.md) fetched these from the Overpass API for one region around KTTA. That worked, but:

- Overpass was often overloaded (502/504 errors) even for that one region. The pipeline needs every US airport, every 28 days, unattended.
- Overpass returns ways and relations as lists of points. Aerodrome relations have to be assembled into polygons in our code, which would add shapely to the project.

Overture Maps republishes OSM's aeroway features in its `base/infrastructure` theme (subtype `airport`), with polygons already assembled. It keeps the OSM tags (`faa`, `icao`, …) and the OSM ID of each feature. The pipeline will read Overture with DuckDB anyway for restaurants.

A spike against Overture release 2026-12-16.0, for the experiment's 128 airports:

- Overture gave 63 airports a boundary; the experiment's Overpass data gave 55. 53 were in both. Overture added 10 (among them CLT, GSO, ROA) and lacked 2 (RWI, ISO), which Overture has only as points.
- Aprons are there as polygons. Terminals aren't identifiable: Overture's buildings theme has no terminal class and doesn't keep OSM tags.
- The latest release can be found by listing Overture's S3 bucket. Old releases are deleted after a few months.

## Decision

We will read OSM airport boundaries and aprons from Overture Maps' `base/infrastructure` theme with DuckDB, always using the latest release unless one is named. We will not use Overpass in the pipeline.

The ramp is built from aprons only.

## Alternatives considered

- **Overpass, split by state with retries:** proven in the experiment, and gives terminals too. But it stays dependent on a shared, often overloaded service for an unattended job, and needs polygon assembly code.
- **OSM extracts (Geofabrik PBF files) processed locally:** dependable and complete, but means downloading and processing several GB of US data each cycle on the home cluster, for a few thousand polygons.

## Consequences

- The pipeline reads one source with one tool for both boundaries and restaurants.
- Overture lags OSM by its release schedule (roughly monthly), so OSM edits take a few weeks to show up.
- No terminals in ramps. This matters little at GA fields, and mostly affects airline airports.
- Some aerodromes mapped in OSM are missing as polygons in Overture (RWI, ISO in the spike). Marking the ramp by hand covers these.
- Overture's schema can change between releases (class names, columns). A schema change shows up as a failed or empty step, which is worth checking when a rebuild's boundary count drops sharply.
- The DuckDB `httpfs` and `spatial` extensions are downloaded on first use, so the pipeline's container needs internet access, as it does for the S3 reads.
