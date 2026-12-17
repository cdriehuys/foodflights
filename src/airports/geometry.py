"""Geometry helpers that work in metres anywhere in the US, including Alaska and Guam."""

from django.contrib.gis.gdal import CoordTransform, SpatialReference

WGS84 = SpatialReference(4326)


def local_srs(point):
    """An azimuthal-equidistant projection centred on `point`, in metres. Distances from
    the centre are exact, and nearby distances are close enough for airport-sized areas."""
    return SpatialReference(
        f"+proj=aeqd +lat_0={point.y} +lon_0={point.x} +datum=WGS84 +units=m +no_defs"
    )


def to_local(geom, srs):
    return geom.transform(CoordTransform(WGS84, srs), clone=True)


def circle(point, radius_m):
    """A polygon approximating a circle of `radius_m` metres around `point` (WGS84)."""
    srs = local_srs(point)
    area = to_local(point, srs).buffer(radius_m, quadsegs=16)
    area.transform(CoordTransform(srs, WGS84))
    area.srid = 4326
    return area
