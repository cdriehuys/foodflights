# Data-quality experiment (December 2026)

A throwaway script, not the app. The question it answers: how well does open data find food on or near airports within range of KTTA?

## What it does

1. Takes public-use, open airports within 120 nm of KTTA from the FAA's NASR data (cycle effective 2026-11-26). The radius is 120 nm rather than 100 so the 60J test case is included.
2. Matches each airport to its OpenStreetMap boundary. The "ramp" is the set of aprons and terminals inside that boundary; with no boundary, it falls back to the FAA airport reference point.
3. Finds food places from **OpenStreetMap** (restaurant, cafe, fast_food, bar, pub) and **Overture Maps** (`food_and_drink`, release 2026-12-16.0). Places that appear in both sources are merged.
4. Classifies each place:
   - **on-field**: inside the airport boundary
   - **walkable**: within 800 m (~0.5 mi) of the ramp
   - **nearby**: within 1.5 km
5. Drops Overture places with confidence below 0.5. Flags airline airports (FAR 139 Class I), where terminal food is usually behind security.

## Files

- `fetch.sh`: downloads the inputs into `data/`. That folder is git-ignored and can be rebuilt.
- `analyze.py DATA_DIR OUT_DIR`: runs the matching. Needs `shapely`.
- `results/airports.csv`: one row per airport, with counts per class.
- `results/places.csv`: every match, including the low-confidence ones it dropped (`kept=False`).
- `results/map.html`: a color-coded map with popups. Serve it rather than opening the file directly: OpenStreetMap's tiles require a referrer, which browsers don't send for `file://` pages. Run `python3 -m http.server 8765` in `results/` and open `http://localhost:8765/map.html` (any free port works). It loads Leaflet and map tiles from the internet.

## Results

**Test airports. The classification matched what you expected for all four:**

| Airport | Expected | Found |
|---|---|---|
| KTTA | no food | none |
| KCTZ | no food | none |
| KMTV | food | 1 walkable: Simply Suzanne's Cafe, 411 m from the reference point |
| 60J | food | 20 walkable (Ocean Isle Beach town center) |

**Across the region (128 public-use airports; 98 have ≥ 2,000 ft paved/turf and 100LL):**

- Of the 84 non-airline airports that meet those defaults, **25 have food on-field or walkable**. Within 100 nm, it's 15 of 60.
- Only **55 of 128** airports have a boundary in OpenStreetMap; the rest, including KMTV and KCTZ, are a single point. Without a boundary, "on-field" can't be detected and walking distance is measured from mid-field. So if KMTV's café is on the field, it can only show as walkable.
- **Overture provides most of the restaurant data.** Of 218 on-field or walkable places kept, 155 come only from Overture, 53 from both and 10 only from OSM.
- **Hours are rare:** 18 of 218 places have OSM opening hours.
- **Airline airports are noise for GA.** RDU, ILM and MYR alone account for 57 "on-field" places, nearly all inside terminals. They're flagged, not removed.
- **Some junk:** e.g. "Kershaw County Airport" at KCDN is filed as a restaurant. The confidence cutoff doesn't catch everything.

## What this means for the app

- Overture as the main restaurant source and OSM as a secondary one is the right split.
- The app can't rely on OSM airport boundaries. It needs a fallback for "on-field", such as a radius around the reference point. Better still, let personal notes mark the ramp location and on-field places.
- Treat hours as "unknown" by default, as decided.
- Exclude or clearly mark FAR 139 Class I airports.
- To estimate how many places it misses, the next step is comparing a sample of airports against AirNav by hand.
