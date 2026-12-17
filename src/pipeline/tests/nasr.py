"""Builds small NASR-style airport zips for tests."""

import csv
import io
import zipfile

BASE_FIELDS = [
    "EFF_DATE",
    "SITE_NO",
    "SITE_TYPE_CODE",
    "STATE_CODE",
    "ARPT_ID",
    "CITY",
    "COUNTRY_CODE",
    "ARPT_NAME",
    "FACILITY_USE_CODE",
    "LAT_DECIMAL",
    "LONG_DECIMAL",
    "ARPT_STATUS",
    "FAR_139_TYPE_CODE",
    "FUEL_TYPES",
]
RUNWAY_FIELDS = [
    "EFF_DATE",
    "SITE_NO",
    "SITE_TYPE_CODE",
    "STATE_CODE",
    "ARPT_ID",
    "CITY",
    "COUNTRY_CODE",
    "RWY_ID",
    "RWY_LEN",
    "SURFACE_TYPE_CODE",
    "COND",
]


def airport(site_no, ident, **overrides):
    row = {
        "EFF_DATE": "2026/11/26",
        "SITE_NO": site_no,
        "SITE_TYPE_CODE": "A",
        "STATE_CODE": "NC",
        "ARPT_ID": ident,
        "CITY": "SANFORD",
        "COUNTRY_CODE": "US",
        "ARPT_NAME": f"{ident} AIRPORT",
        "FACILITY_USE_CODE": "PU",
        "LAT_DECIMAL": "35.58243944",
        "LONG_DECIMAL": "-79.10133777",
        "ARPT_STATUS": "O",
        "FAR_139_TYPE_CODE": "",
        "FUEL_TYPES": "100LL,A1+",
    }
    return row | overrides


def runway(site_no, ident, length="6501", surface="ASPH", cond="GOOD"):
    return {
        "EFF_DATE": "2026/11/26",
        "SITE_NO": site_no,
        "SITE_TYPE_CODE": "A",
        "STATE_CODE": "NC",
        "ARPT_ID": "",
        "CITY": "",
        "COUNTRY_CODE": "US",
        "RWY_ID": ident,
        "RWY_LEN": length,
        "SURFACE_TYPE_CODE": surface,
        "COND": cond,
    }


def _csv(fields, rows):
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode("latin-1")


def write_zip(path, airports, runways):
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("APT_BASE.csv", _csv(BASE_FIELDS, airports))
        zf.writestr("APT_RWY.csv", _csv(RUNWAY_FIELDS, runways))
    return path
