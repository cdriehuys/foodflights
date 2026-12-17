# 0002. Use PostgreSQL with PostGIS

- **Status:** Accepted
- **Date:** 2026-12-17

## Context

The app stores airports, restaurants, airport boundary and ramp polygons, and my edits, notes and visits. Most of the questions it answers are spatial: which airports are within range of KTTA, whether a place is inside an airport's boundary, how far it is from the ramp. When I mark an airport's ramp, every place at that airport has to be reclassified ([README](../../README.md#decisions-after-the-experiment)).

The [data-quality experiment](../../experiments/data-quality/README.md) did this matching in Python with shapely. The pipeline will keep doing the bulk matching on each 28-day rebuild, but corrections made in the app need the same spatial logic straight away.

The personal data can't be regenerated, so it needs persistent storage and backups on the home Kubernetes cluster. There is only one user, so concurrent writes aren't a concern.

## Decision

We will use PostgreSQL with the PostGIS extension, accessed through GeoDjango (`django.contrib.gis`). Geometry is stored in spatial fields and queried with the ORM's spatial lookups. The connection comes from `DATABASE_URL`.

## Alternatives considered

- **SQLite + SpatiaLite:** a single file on a volume is the simplest to run and back up, and one writer at a time is enough for one user. But loading the SpatiaLite extension is fiddlier across Python builds and images, and it gets less use and testing with GeoDjango than PostGIS does.
- **Plain SQLite with latitude/longitude as floats:** the simplest option, but all spatial logic would then live only in the pipeline. The app couldn't reclassify places when I mark a ramp, or filter by distance, without duplicating that code by hand.

## Consequences

- The app can run spatial queries itself: radius from home, place inside a boundary, distance to the ramp. Corrections take effect without waiting for a rebuild.
- A PostgreSQL server is needed in development (a `db` service in the devcontainer) and on the cluster, with a persistent volume.
- Backups use `pg_dump`. They must run on a schedule, since this database holds the only copy of my edits.
- The app image needs the GDAL, GEOS and PROJ system libraries.
- Upgrading PostgreSQL across major versions takes a dump and restore, or `pg_upgrade`.
