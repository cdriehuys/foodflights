# 0005. Use Overpass for OSM restaurants, queried around airports

- **Status:** Accepted
- **Date:** 2026-12-17

## Context

Restaurants come from Overture Maps (main source) and OpenStreetMap (secondary). In the [data-quality experiment](../../experiments/data-quality/README.md), 63 of 218 kept places were in OSM, 10 of them only there. OSM `opening_hours` is the only free source of hours.

[ADR 0004](0004-use-overture-for-osm-airport-data.md) moved OSM airport boundaries from Overpass to Overture's `base` theme, because Overpass was often overloaded. That route doesn't exist for restaurants: checked against release 2026-12-16.0, Overture's `base` theme has no OSM `amenity` food features, and its `places` theme is built from Meta, Foursquare, Microsoft and other providers, not OSM.

Only places near airports are needed: a few thousand airports, each with an area of a few square kilometres.

## Decision

We will read OSM restaurants, cafes, fast food, bars and pubs from the Overpass API. The query covers only the area within the nearby limit of each airport's on-field area, batched about 200 airports per query (each query costs Overpass ~40 s however small it is) and sorted so each batch is compact.

Each query is retried with backoff when Overpass is busy (HTTP 429/5xx, timeouts, or a "runtime error" remark), with a pause between queries. If a query still fails, the step fails and the previous places stay in the database.

## Alternatives considered

- **Overture only:** simplest, but loses the only source of opening hours and the places only OSM has.
- **OSM extracts (Geofabrik PBF) processed locally:** dependable, but means downloading and filtering a ~11 GB US extract every cycle on the home cluster for a few thousand points.
- **One Overpass query per state or region:** fewer queries, but larger ones that are more likely to time out on a busy server, and they fetch every restaurant in the region, not just those near airports.

## Consequences

- Places has two sources and two tools: DuckDB for Overture, HTTP for Overpass.
- The step depends on a shared public service. A busy day can fail a rebuild; it's safe to rerun. If this happens often, `OVERPASS_URL` can point at another Overpass instance (a public mirror or one on the cluster).
- About 25 queries per rebuild, taking 20–30 minutes in all.
