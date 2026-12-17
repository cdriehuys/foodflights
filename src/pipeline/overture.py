"""Reading Overture Maps releases from its public S3 bucket with DuckDB.

See https://docs.overturemaps.org/getting-data/
"""

import duckdb
from django.conf import settings

BUCKET = "s3://overturemaps-us-west-2/release"

# (xmin, ymin, xmax, ymax) boxes around US land with airports, used to prune the scan.
US_BBOXES = (
    (-125.0, 24.4, -66.9, 49.5),  # contiguous US
    (-180.0, 51.0, -129.9, 71.5),  # Alaska
    (172.0, 51.0, 180.0, 54.0),  # Aleutians west of the antimeridian
    (-160.6, 18.8, -154.7, 22.4),  # Hawaii
    (-68.0, 17.6, -64.5, 18.6),  # Puerto Rico and US Virgin Islands
    (144.5, 13.2, 146.1, 20.6),  # Guam and Northern Mariana Islands
    (-171.1, -14.6, -168.1, -11.0),  # American Samoa
    (-177.5, 28.1, -177.3, 28.3),  # Midway Atoll
)


def connect():
    con = duckdb.connect()
    con.sql("INSTALL httpfs; LOAD httpfs; INSTALL spatial; LOAD spatial;")
    con.sql("SET s3_region = 'us-west-2'; SET geometry_always_xy = true;")
    # DuckDB otherwise takes up to 80% of RAM, and its insertion-order buffers aren't needed
    con.execute(
        f"SET memory_limit = '{settings.OVERTURE_MEMORY_LIMIT}';"
        "SET preserve_insertion_order = false;"
    )
    return con


def list_releases(con):
    rows = con.sql(
        f"SELECT DISTINCT regexp_extract(file, 'release/([^/]+)/', 1) "
        f"FROM glob('{BUCKET}/*/theme=base/type=infrastructure/*')"
    ).fetchall()
    return [r[0] for r in rows]


def _release_key(release):
    date, _, number = release.partition(".")
    return date, int(number or 0)


def latest_release(con):
    """The newest release in the bucket. Old releases are removed, so it isn't pinned."""
    return max(list_releases(con), key=_release_key)


def path(release, theme, type_):
    return f"{BUCKET}/{release}/theme={theme}/type={type_}/*"


def us_bbox_filter():
    """SQL matching features whose bounding box overlaps one of US_BBOXES."""
    return " OR ".join(
        f"(bbox.xmin <= {xmax} AND bbox.xmax >= {xmin} "
        f"AND bbox.ymin <= {ymax} AND bbox.ymax >= {ymin})"
        for xmin, ymin, xmax, ymax in US_BBOXES
    )
