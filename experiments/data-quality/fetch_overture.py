"""Download Overture Maps food_and_drink places for the experiment's bounding box to CSV.

Usage: python fetch_overture.py RELEASE OUT_CSV   (e.g. 2026-12-16.0 data/overture_food.csv)
"""

import sys

import duckdb

release, out = sys.argv[1], sys.argv[2]
c = duckdb.connect()
c.sql(
    "INSTALL httpfs; LOAD httpfs; INSTALL spatial; LOAD spatial; SET s3_region='us-west-2';"
)
c.sql(f"""COPY (SELECT id, names.primary AS name, ST_X(geometry) lon, ST_Y(geometry) lat, basic_category,
  array_to_string(taxonomy.hierarchy, '>') hierarchy, confidence, operating_status
FROM read_parquet('s3://overturemaps-us-west-2/release/{release}/theme=places/type=place/*')
WHERE bbox.xmin BETWEEN -81.7 AND -76.5 AND bbox.ymin BETWEEN 33.5 AND 37.7
  AND taxonomy.hierarchy[1] = 'food_and_drink')
TO '{out}' (HEADER)""")
