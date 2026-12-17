#!/usr/bin/env bash
# Download the experiment's inputs into DATA_DIR (default: ./data, which is git-ignored).
# Needs: curl, python3 with duckdb (for Overture). Update the cycle/release values as needed.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
data="${1:-$here/data}"
FAA_CYCLE="${FAA_CYCLE:-26_Nov_2026}"        # FAA 28-day cycle effective date
OVERTURE_RELEASE="${OVERTURE_RELEASE:-2026-12-16.0}"

mkdir -p "$data/faa"
curl -sSfL -o "$data/faa/apt.zip" "https://nfdc.faa.gov/webContent/28DaySub/extra/${FAA_CYCLE}_APT_CSV.zip"
python3 -I -c "import sys, zipfile; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])" "$data/faa/apt.zip" "$data/faa/x"

# Overpass is often overloaded (502/504); rerun if this fails.
curl -sSf -A "foodflights-experiment" --data-urlencode "data@$here/overpass.ql" \
  https://overpass-api.de/api/interpreter -o "$data/osm.json"

python3 "$here/fetch_overture.py" "$OVERTURE_RELEASE" "$data/overture_food.csv"
