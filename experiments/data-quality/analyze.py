"""Throwaway data-quality experiment: how well does open data find food at airports near a home base?

Inputs (downloaded separately, see README.md in this folder):
  FAA NASR APT_BASE.csv / APT_RWY.csv, an Overpass JSON dump (aerodromes, aprons, terminals,
  food amenities), and an Overture Maps food_and_drink places CSV.

Usage: python analyze.py DATA_DIR OUT_DIR
"""

import csv
import json
import math
import re
import sys
from collections import defaultdict

from shapely.geometry import LineString, Point, Polygon
from shapely.ops import linemerge, polygonize, unary_union

HOME = "TTA"
RADIUS_NM = 120
ON_FIELD_BUFFER_M = 0  # inside the OSM aerodrome polygon
WALK_M = 800  # ~0.5 mi from the ramp
NEARBY_M = 1500
OVERTURE_MIN_CONFIDENCE = 0.5
DEDUPE_M = 150

FOOD_OSM = {"restaurant", "cafe", "fast_food", "bar", "pub"}
SURFACE_OK = {"ASPH", "CONC", "TURF", "ASPH-CONC", "ASPH-TURF", "CONC-TURF"}


def nm_between(lat1, lon1, lat2, lon2):
    r = 3440.065
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def meters_between(lat1, lon1, lat2, lon2):
    return nm_between(lat1, lon1, lat2, lon2) * 1852


def load_faa(data_dir):
    base = {}
    with open(f"{data_dir}/faa/x/APT_BASE.csv", encoding="latin-1") as f:
        for r in csv.DictReader(f):
            if (
                r["SITE_TYPE_CODE"] == "A"
                and r["FACILITY_USE_CODE"] == "PU"
                and r["ARPT_STATUS"] == "O"
            ):
                base[r["SITE_NO"]] = {
                    "id": r["ARPT_ID"],
                    "name": r["ARPT_NAME"].title(),
                    "city": r["CITY"].title(),
                    "state": r["STATE_CODE"],
                    "lat": float(r["LAT_DECIMAL"]),
                    "lon": float(r["LONG_DECIMAL"]),
                    "fuel": r["FUEL_TYPES"],
                    # FAR 139 Class I = scheduled airline service; terminal food is usually behind security
                    "airline_airport": r["FAR_139_TYPE_CODE"].startswith("I "),
                    "runways": [],
                }
    with open(f"{data_dir}/faa/x/APT_RWY.csv", encoding="latin-1") as f:
        for r in csv.DictReader(f):
            if r["SITE_NO"] in base and r["RWY_LEN"]:
                base[r["SITE_NO"]]["runways"].append(
                    (int(r["RWY_LEN"]), r["SURFACE_TYPE_CODE"])
                )
    home = next(a for a in base.values() if a["id"] == HOME)
    out = []
    for a in base.values():
        a["dist_nm"] = nm_between(home["lat"], home["lon"], a["lat"], a["lon"])
        if a["dist_nm"] <= RADIUS_NM:
            usable = [ln for ln, s in a["runways"] if s in SURFACE_OK]
            a["longest_ft"] = max(usable, default=0)
            a["meets_defaults"] = a["longest_ft"] >= 2000 and "100LL" in a["fuel"]
            out.append(a)
    return sorted(out, key=lambda a: a["dist_nm"])


def osm_polygon(el):
    """Build a polygon from an Overpass 'out geom' way or relation."""
    if el["type"] == "way" and "geometry" in el:
        pts = [(g["lon"], g["lat"]) for g in el["geometry"]]
        if len(pts) >= 4 and pts[0] == pts[-1]:
            return Polygon(pts)
        return None
    if el["type"] == "relation":
        lines = [
            LineString([(g["lon"], g["lat"]) for g in m["geometry"]])
            for m in el.get("members", [])
            if m.get("type") == "way"
            and m.get("role") in ("outer", "")
            and len(m.get("geometry", [])) >= 2
        ]
        polys = list(polygonize(linemerge(lines))) if lines else []
        return unary_union(polys) if polys else None
    return None


def el_point(el):
    if el["type"] == "node":
        return el["lat"], el["lon"]
    c = el.get("center")
    if c:
        return c["lat"], c["lon"]
    if "geometry" in el:
        g = el["geometry"]
        return sum(p["lat"] for p in g) / len(g), sum(p["lon"] for p in g) / len(g)
    if "bounds" in el:
        b = el["bounds"]
        return (b["minlat"] + b["maxlat"]) / 2, (b["minlon"] + b["maxlon"]) / 2
    return None


def load_osm(data_dir):
    with open(f"{data_dir}/osm.json") as f:
        els = json.load(f)["elements"]
    aerodromes, ramps, food = [], [], []
    for el in els:
        t = el.get("tags", {})
        pt = el_point(el)
        if not pt:
            continue
        if t.get("aeroway") == "aerodrome":
            aerodromes.append(
                {"tags": t, "poly": osm_polygon(el), "lat": pt[0], "lon": pt[1]}
            )
        elif t.get("aeroway") in ("apron", "terminal"):
            ramps.append({"kind": t["aeroway"], "lat": pt[0], "lon": pt[1]})
        elif t.get("amenity") in FOOD_OSM:
            food.append(
                {
                    "source": "osm",
                    "name": t.get("name", "(unnamed)"),
                    "category": t["amenity"],
                    "lat": pt[0],
                    "lon": pt[1],
                    "hours": t.get("opening_hours", ""),
                    "confidence": "",
                }
            )
    return aerodromes, ramps, food


def load_overture(data_dir):
    out = []
    with open(f"{data_dir}/overture_food.csv") as f:
        for r in csv.DictReader(f):
            if r["operating_status"] and r["operating_status"] != "open":
                continue
            out.append(
                {
                    "source": "overture",
                    "name": r["name"] or "(unnamed)",
                    "category": r["basic_category"],
                    "lat": float(r["lat"]),
                    "lon": float(r["lon"]),
                    "hours": "",
                    "confidence": float(r["confidence"] or 0),
                }
            )
    return out


def match_aerodrome(apt, aerodromes):
    ids = {apt["id"], "K" + apt["id"]}
    for a in aerodromes:
        t = a["tags"]
        if ids & {t.get("faa"), t.get("icao"), t.get("ref"), t.get("faa_lid")}:
            return a
    best = min(
        aerodromes,
        key=lambda a: meters_between(apt["lat"], apt["lon"], a["lat"], a["lon"]),
    )
    if meters_between(apt["lat"], apt["lon"], best["lat"], best["lon"]) < 2500:
        return best
    return None


def norm(name):
    return re.sub(r"[^a-z0-9]", "", name.lower().replace("&", "and"))


def classify(apt, osm_aero, ramps, places):
    poly = osm_aero["poly"] if osm_aero else None
    ramp_pts = [
        (r["lat"], r["lon"])
        for r in ramps
        if poly is not None and poly.contains(Point(r["lon"], r["lat"]))
    ]
    ramp_source = "apron/terminal" if ramp_pts else "airport reference point"
    if not ramp_pts:
        ramp_pts = [(apt["lat"], apt["lon"])]

    hits = []
    for p in places:
        # cheap prefilter: within ~5 km of the reference point
        if abs(p["lat"] - apt["lat"]) > 0.05 or abs(p["lon"] - apt["lon"]) > 0.06:
            continue
        d_ramp = min(meters_between(p["lat"], p["lon"], la, lo) for la, lo in ramp_pts)
        inside = poly is not None and poly.contains(Point(p["lon"], p["lat"]))
        if inside:
            cls = "on-field"
        elif d_ramp <= WALK_M:
            cls = "walkable"
        elif d_ramp <= NEARBY_M:
            cls = "nearby"
        else:
            continue
        hits.append({**p, "class": cls, "ramp_m": round(d_ramp)})

    # merge OSM + Overture duplicates (same normalized name nearby, or near-identical position)
    merged = []
    for h in sorted(hits, key=lambda h: h["source"] != "osm"):
        dup = next(
            (
                m
                for m in merged
                if (
                    norm(m["name"])
                    and norm(m["name"]) == norm(h["name"])
                    and meters_between(m["lat"], m["lon"], h["lat"], h["lon"])
                    < DEDUPE_M
                )
                or meters_between(m["lat"], m["lon"], h["lat"], h["lon"]) < 15
            ),
            None,
        )
        if dup:
            dup["sources"].add(h["source"])
            dup["confidence"] = dup["confidence"] or h["confidence"]
        else:
            merged.append({**h, "sources": {h["source"]}})
    return merged, ramp_source


def main(data_dir, out_dir):
    airports = load_faa(data_dir)
    aerodromes, ramps, osm_food = load_osm(data_dir)
    places = osm_food + load_overture(data_dir)
    order = {"on-field": 0, "walkable": 1, "nearby": 2}

    rows, summary = [], []
    for apt in airports:
        aero = match_aerodrome(apt, aerodromes)
        hits, ramp_source = classify(apt, aero, ramps, places)
        good = [
            h
            for h in hits
            if "osm" in h["sources"]
            or (h["confidence"] or 0) >= OVERTURE_MIN_CONFIDENCE
        ]
        counts = defaultdict(int)
        for h in good:
            counts[h["class"]] += 1
        summary.append(
            {
                **apt,
                "osm_boundary": bool(aero and aero["poly"] is not None),
                "ramp_source": ramp_source,
                "on_field": counts["on-field"],
                "walkable": counts["walkable"],
                "nearby": counts["nearby"],
                "low_conf_dropped": len(hits) - len(good),
            }
        )
        for h in sorted(hits, key=lambda h: (order[h["class"]], h["ramp_m"])):
            rows.append(
                {
                    "airport": apt["id"],
                    "class": h["class"],
                    "name": h["name"],
                    "category": h["category"],
                    "ramp_m": h["ramp_m"],
                    "sources": "+".join(sorted(h["sources"])),
                    "overture_confidence": h["confidence"],
                    "osm_hours": h["hours"],
                    "kept": h in good,
                    "lat": round(h["lat"], 6),
                    "lon": round(h["lon"], 6),
                }
            )

    with open(f"{out_dir}/places.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    with open(f"{out_dir}/airports.csv", "w", newline="") as f:
        keys = [
            "id",
            "name",
            "city",
            "state",
            "dist_nm",
            "longest_ft",
            "fuel",
            "meets_defaults",
            "airline_airport",
            "osm_boundary",
            "ramp_source",
            "on_field",
            "walkable",
            "nearby",
            "low_conf_dropped",
        ]
        w = csv.DictWriter(f, fieldnames=keys, extrasaction="ignore")
        w.writeheader()
        for s in summary:
            w.writerow({**s, "dist_nm": round(s["dist_nm"], 1)})
    with open(f"{out_dir}/map-data.js", "w") as f:
        f.write(
            "window.AIRPORTS = "
            + json.dumps(
                [
                    {
                        k: s[k]
                        for k in (
                            "id",
                            "name",
                            "lat",
                            "lon",
                            "dist_nm",
                            "longest_ft",
                            "fuel",
                            "meets_defaults",
                            "airline_airport",
                            "on_field",
                            "walkable",
                            "nearby",
                        )
                    }
                    for s in summary
                ]
            )
            + ";\n"
        )
        f.write(
            "window.PLACES = "
            + json.dumps([r for r in rows if r["kept"] and r["class"] != "nearby"])
            + ";\n"
        )
    print(f"{len(summary)} airports, {len(rows)} place matches -> {out_dir}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
