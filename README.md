# FoodFlights

A personal, self-hosted web tool for finding US airports with food on the field or a short walk from the ramp, and keeping track of where I've been.

Status: early development. A Django project with a custom user model, the data models (airports, places, and my notes, visits and corrections), the data pipeline (FAA airports and runways, OSM boundaries and ramps, restaurants from Overture and OSM, classified as on-field, walkable or nearby), and a first front end: a map, a list and airport pages, without filters yet. See [Development](#development).

## Why self-hosted works

The airport and restaurant data are both open and downloadable, and their licenses allow storing them. Crowd-sourced aviation sites (AirNav, AOPA's directory, ForeFlight/Garmin, "$100 hamburger" sites) know more about specific places, but they offer no open API or bulk license. They stay references to check by hand, and my own notes fill the gap.

## Decisions

The reasoning behind long-term decisions is recorded in [docs/decisions/](docs/decisions/README.md).

| Topic | Decision |
|---|---|
| Users | Just me. A single login for the Django admin; no sign-up or multi-user features |
| Geography | US only |
| Home base | KTTA (Raleigh Exec Jetport, Sanford NC) |
| Default range | ~100 nm |
| Aircraft | Light single (C172/PA-28): ≥ 2,000 ft paved or good turf, 100LL preferred |
| Filters | Radius from home, runway length/surface, fuel, restaurant hours |
| Devices | Phone (day-of) and desktop (planning); personal data syncs between them |
| Hosting | Existing home Kubernetes cluster, reached only over Tailscale |
| Hours | Free sources only: OSM hours where present, otherwise "unknown" with a link out; my notes override |
| Food types | Fast food hidden by default (a category filter, not deleted from the data) |
| Corrections | A backend that records my edits: free data has false positives, so I need to fix it myself |

## Data sources

| Need | Source | Notes |
|---|---|---|
| Airports, runways, fuel, airline service | FAA NASR (28-day cycle) | Public domain. FAR 139 Class I flags airline airports |
| Airport boundary, ramp (aprons) | OpenStreetMap, via Overture Maps' base theme ([ADR 0004](docs/decisions/0004-use-overture-for-osm-airport-data.md)) | About 70% of airports have a boundary (3,300 of 4,720); about half of those within 120 nm of KTTA |
| Restaurants | Overture Maps (main), OpenStreetMap via the Overpass API (secondary, [ADR 0005](docs/decisions/0005-use-overpass-for-osm-restaurants.md)) | Open licenses; Overture has far more coverage |
| Hours | OpenStreetMap `opening_hours` + my notes | Usually missing (~8% of places) |
| Pilot knowledge | My notes | "verified", "closed", "crew car", ramp location, visited dates |

## Architecture shape

1. **Data pipeline.** A scheduled job in the cluster on the FAA's 28-day cycle. It downloads FAA, OSM and Overture data, matches restaurants to airports and classifies each as on-field, walkable (≤ ~800 m from the ramp) or nearby. The output is a small dataset (a few MB) that can be thrown away and rebuilt.
2. **Front end.** A mobile-friendly map and list with filters. It must work offline: small rural fields often have weak cell signal. The dataset is cached on the phone; note and visit edits are saved locally and sync when back online.
3. **Backend and personal data store.** A small backend that records my edits, notes and visits in one database with persistent storage, **backed up**. It's the only part that can't be regenerated, so it's kept separate from the pipeline output. Edits I need to make:
   - mark a place as nonexistent, closed or not worth it (hidden from then on)
   - add a place the data missed
   - fix a classification (e.g. walkable → on-field) or a category
   - mark the ramp location for airports with no OSM boundary

   **Edits must survive the 28-day rebuild.** Each edit is stored against the source's ID (Overture or OSM), with name and location as a fallback, since source IDs can change between releases. The pipeline re-links my edits after each rebuild, and flags any edit that no longer matches a place. Corrections are applied when reading, never written into the pipeline's rows. See [ADR 0003](docs/decisions/0003-reference-pipeline-data-by-stable-keys.md) and [ADR 0006](docs/decisions/0006-apply-corrections-at-read-time.md).
4. **Access.** Reachable only on the tailnet, using Tailscale's HTTPS certificates. HTTPS is required for offline caching in the browser.

## Data-quality experiment (December 2026)

See [experiments/data-quality/](experiments/data-quality/README.md) for method, scripts, results and a map.

- The test airports came out as expected: KTTA and KCTZ have no food; KMTV and 60J do.
- 25 of 84 non-airline airports within 120 nm that meet the aircraft defaults have food on-field or walkable.
- Overture supplies most of the restaurants. OSM boundaries are often missing, which makes "on-field" detection unreliable without a fallback.
- Airline airports (RDU, ILM, MYR) need excluding or marking: their terminal food is behind security.
- My review: overall results look reasonable, with some false positives (e.g. "Aviator Brewing Company" at 5W5 doesn't appear to exist). Fast food isn't interesting to me. Both led to the corrections backend and the fast-food filter above.

## Later ideas

- Import a logbook (ForeFlight / MyFlightbook CSV) to mark visited airports automatically
- Walking distance along real paths instead of straight-line distance
- Suggestions: unvisited, within range, good food

## Decisions after the experiment

- **Airport data:** FAA data looks solid on review. How many restaurants the open data misses will show up through use, as I add missing places.
- **Airports with no OSM boundary:** default to a radius around the FAA reference point. This will be the most common thing I correct, so it must be quick:
  - reclassifying a place (walkable ↔ on-field) is a one-tap edit
  - marking an airport's ramp once reclassifies all of its places
- **Hosting:** the only requirement is a container image.
- **Stack: Python + Django**, for both the pipeline and the app:
  - The pipeline is the hardest part, and it's geodata work (DuckDB on Overture's files, polygon tests, matching places). Python's tools for that are the most mature, and the experiment already works in Python.
  - The Django admin is close to a free corrections interface for editing places, notes and visits.
  - Go's advantages (one binary, concurrency) matter little for a one-user app, and DuckDB from Go needs C bindings, which undercuts the single static binary.
  - One image serves both roles: the web app, and the pipeline as a management command run by a scheduled Kubernetes job.
- **Database: PostgreSQL with PostGIS**, through GeoDjango, so the app can run spatial queries itself (radius from home, place inside an airport boundary, reclassifying when a ramp is marked). See [ADR 0002](docs/decisions/0002-use-postgresql-with-postgis.md).

## Next steps

Planned work is tracked in [GitHub issues](https://github.com/cdriehuys/foodflights/issues).

## Development

Open the repo in its devcontainer. It runs two containers: the app container with Python (via uv) and the GDAL/GEOS/PROJ libraries, and a `db` container running PostgreSQL with PostGIS. `uv sync` runs when the container is created.

```sh
uv run python manage.py migrate
uv run python manage.py rebuild   # load the data; see src/pipeline/ below
uv run python manage.py createsuperuser
uv run python manage.py runserver
```

The app is at <http://localhost:8000/> and the admin at <http://localhost:8000/admin/>; both use the superuser's login. To debug the server, run the **Django: runserver** configuration from VS Code's Run and Debug view.

- `src/`: the Django code. `manage.py` is at the root and adds `src/` to the import path.
- `src/config/`: Django settings and URLs. Settings come from environment variables: `DATABASE_URL` and `DJANGO_DEBUG` (the devcontainer sets both), plus `DJANGO_SECRET_KEY` and `DJANGO_ALLOWED_HOSTS`, which are required when debug is off. `OVERPASS_URL` picks another Overpass API instance, and `OVERTURE_MEMORY_LIMIT` (default `3GB`) caps DuckDB's memory when reading Overture.
- `src/accounts/`: the custom user model (`accounts.User`, set as `AUTH_USER_MODEL`).
- `src/airports/`: airports and runways from FAA NASR, with OpenStreetMap boundary and ramp geometry.
- `src/places/`: food places from Overture and OpenStreetMap, each matched to one airport and classified as on-field, walkable or nearby. `Place.objects.with_corrections()` adds my corrections (`effective_classification`, `effective_category`, `effective_is_fast_food`, `hidden_reason`), and `Place.objects.shown()` also leaves out hidden places.
- `src/personal/`: my notes, visits and corrections. They refer to airports by FAA site number and to places by source IDs, name and location, so they survive the pipeline rebuilding airports and places. References that no longer match a place show under the admin's **Unmatched** filter. Saving a ramp mark reclassifies that airport's places, and saving an added place updates its place row, straight away.
- `src/web/`: the front end, server-rendered pages with Leaflet (vendored under `static/web/vendor/`) and OpenStreetMap tiles. Every page needs a login, through the admin's login page. Until there are filters, food means a shown place (corrections applied) that is on-field or walkable and isn't fast food; `web/queries.py` holds these rules. Airports with no food are left out.
  - `/`: a map of airports with food, coloured by the best class of food, with airline airports outlined. Centred on `HOME_AIRPORT` (setting), with the ~100 nm default range drawn. It loads its data from `/airports.json`.
  - `/list/`: the same airports, nearest to `HOME_AIRPORT` first.
  - `/airports/<ident>/`: an airport's food (class, category, distance from the ramp, OSM hours or "Hours unknown" with a Google Maps link), runways, fuel, a warning on airline airports, and a map with the OSM boundary and ramp.
- `src/pipeline/`: the data pipeline. `manage.py rebuild` runs its steps in order; `--only STEP` runs one.
  - `faa`: downloads the current FAA NASR cycle and replaces airports and runways with all public-use, open US airports, keeping each airport's row (by FAA site number). `--cycle YYYY-MM-DD` picks another cycle and `--faa-zip PATH` loads a downloaded `*_APT_CSV.zip`.
  - `osm`: sets each airport's boundary (OSM aerodrome polygon) and ramp (aprons inside it) from Overture Maps' base theme, read with DuckDB from Overture's S3 bucket. See [ADR 0004](docs/decisions/0004-use-overture-for-osm-airport-data.md). `--overture-release` picks a release other than the latest. Takes a few minutes. Airports with no boundary use a circle of `ON_FIELD_FALLBACK_M` (setting) around the reference point instead.
  - `places`: loads food places within `NEARBY_M` (setting) of each airport's on-field area. Overture `food_and_drink` places come from DuckDB; OSM restaurants, cafes, fast food, bars and pubs come from the Overpass API, batched by airport ([ADR 0005](docs/decisions/0005-use-overpass-for-osm-restaurants.md)). Places in both sources are merged (same name within 150 m, or any within 15 m). Overture places with confidence below 0.5 are dropped unless OSM has them too. Each place is assigned to the nearest airport; the `classify` step classifies it. Rows are updated in place by source ID, and places added by hand are kept. `--overture-release` applies here too. Takes 30–40 minutes, mostly waiting on Overpass, and loads about 100,000 places.
  - `classify`: classifies each place relative to its airport. **On-field**: inside the OSM boundary or, with no boundary, within `ON_FIELD_FALLBACK_M` of the reference point. **Walkable**: within `WALKABLE_M` (setting) of the ramp: my ramp mark, else the OSM aprons, else the reference point. **Nearby**: any other place. Each place also gets its distance from the ramp. Airline airports (FAR 139 Class I) aren't excluded; the step reports how many on-field and walkable places they have. Places added by hand keep their own class. Runs in PostGIS and takes seconds.
  - `corrections`: gives each added place a place row (no source IDs) and deletes hand-made rows that no added place owns. Then it re-links notes, visits and corrections to the rebuilt places: by Overture ID, then OSM ID, then the same name within 150 m. A place takes at most one correction. References that don't match are kept and listed in the output for review.
- Run tests with `uv run pytest`. They use the devcontainer's PostGIS database, where pytest-django creates a separate test database. Tests can't use the network (`src/conftest.py` blocks it), so downloads must be stubbed.
- Lint and format with `uv run ruff check .` and `uv run ruff format .`.
