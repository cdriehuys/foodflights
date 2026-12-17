# 0003. Reference pipeline data by stable keys, not cascading foreign keys

- **Status:** Accepted
- **Date:** 2026-12-17

## Context

The database holds two kinds of data ([README](../../README.md#architecture-shape)):

- **Pipeline output:** airports, runways and places. The pipeline rebuilds them on each FAA 28-day cycle from FAA, OpenStreetMap and Overture data, and they can be thrown away and rebuilt at any time.
- **Personal data:** my notes, visits and corrections (hidden places, reclassifications, added places, ramp locations). Nothing else holds a copy of it, so it can't be regenerated.

Personal data is about pipeline rows: a note on an airport, a correction to a place. With ordinary foreign keys, deleting or replacing a pipeline row would delete my data with it (`CASCADE`), or block the rebuild (`PROTECT`). The pipeline needs to be free to delete and recreate rows.

The keys differ in how stable they are:

- An FAA site number (`SITE_NO`) identifies an airport across NASR cycles.
- A place has an Overture ID, an OSM ID, both, or neither (places I add by hand). Source IDs can change between releases, and a place can disappear from the data.

## Decision

Personal data never cascades from pipeline data. It refers to it by keys that outlive a rebuild:

- **Airports** are referenced by FAA site number: a foreign key with `to_field="site_no"`, `db_constraint=False` and `on_delete=DO_NOTHING`. When an airport row is deleted and re-imported, references attach to the new row without any re-linking.
- **Places** are referenced by a nullable foreign key to the current row (`on_delete=SET_NULL`), together with a snapshot of the place's Overture ID, OSM ID, name and location, copied when the reference is saved. After a rebuild, the pipeline re-links each reference by source ID, falling back to name and location. A reference left without a match is flagged for review, not deleted.

This lives in `src/personal/models.py` (`airport_field`, `PlaceReference`).

## Alternatives considered

- **Ordinary foreign keys with `CASCADE`:** a rebuild that deletes rows would silently delete my notes and corrections.
- **Ordinary foreign keys with `PROTECT`:** a rebuild couldn't remove an airport or place that has personal data, so closed restaurants and changed source IDs would pile up. Every update would have to happen in place.
- **Never delete pipeline rows; only update them in place:** this keeps ordinary foreign keys, but only works if matching new data to existing rows is always right. For places it isn't: source IDs change, and two releases may describe the same restaurant differently. The pipeline would end up with the same matching logic anyway, just with my data at risk when it gets a match wrong.
- **Snapshot only, no foreign key to the place:** simpler, but every read (the admin, the front end) would have to match by ID or location instead of following a link.

## Consequences

- The pipeline can rebuild airports and places however it likes: truncate and reload, or update in place.
- The database doesn't enforce airport references. A record can point at a site number that's no longer imported (an airport that closed). Reading the related airport then raises `DoesNotExist`; `airport_id` still holds the site number.
- Place references can go stale. Re-linking them and reporting unmatched ones is the pipeline's job (#12), and the admin can filter for unmatched records.
- The snapshot copies a place's details at the time the reference is saved. It goes out of date if the source data changes, until the pipeline re-links the reference and refreshes it.
