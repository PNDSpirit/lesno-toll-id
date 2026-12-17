"""Geographic helpers for Bulgarian boundary snapping and checkpoint scoring."""

from __future__ import annotations

import math
from collections.abc import Iterable
from typing import Any

EARTH_RADIUS_KM = 6371.0088
BOUNDARY_TOLERANCE_KM = 0.001

LatLon = tuple[float, float]
Vector = tuple[float, float, float]


def _vector(lat: float, lon: float) -> Vector:
    latitude = math.radians(lat)
    longitude = math.radians(lon)
    latitude_cosine = math.cos(latitude)
    return (
        latitude_cosine * math.cos(longitude),
        latitude_cosine * math.sin(longitude),
        math.sin(latitude),
    )


def _dot(left: Vector, right: Vector) -> float:
    return left[0] * right[0] + left[1] * right[1] + left[2] * right[2]


def _cross(left: Vector, right: Vector) -> Vector:
    return (
        left[1] * right[2] - left[2] * right[1],
        left[2] * right[0] - left[0] * right[2],
        left[0] * right[1] - left[1] * right[0],
    )


def _norm(vector: Vector) -> float:
    return math.sqrt(_dot(vector, vector))


def _unit(vector: Vector) -> Vector | None:
    length = _norm(vector)
    if length < 1e-15:
        return None
    return (vector[0] / length, vector[1] / length, vector[2] / length)


def _angle(left: Vector, right: Vector) -> float:
    return math.atan2(_norm(_cross(left, right)), max(-1.0, min(1.0, _dot(left, right))))


def _coordinate(vector: Vector) -> LatLon:
    latitude = math.degrees(math.atan2(vector[2], math.hypot(vector[0], vector[1])))
    longitude = math.degrees(math.atan2(vector[1], vector[0]))
    return latitude, longitude


def haversine_km(point: LatLon, other: LatLon) -> float:
    latitude1, longitude1 = map(math.radians, point)
    latitude2, longitude2 = map(math.radians, other)
    delta_latitude = latitude2 - latitude1
    delta_longitude = longitude2 - longitude1
    haversine = (
        math.sin(delta_latitude / 2) ** 2
        + math.cos(latitude1) * math.cos(latitude2) * math.sin(delta_longitude / 2) ** 2
    )
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(min(1.0, haversine)))


def distance_to_segment_km(point: LatLon, start: LatLon, end: LatLon) -> tuple[float, LatLon]:
    """Return shortest spherical distance and nearest point on a minor-arc segment."""
    p = _vector(*point)
    a = _vector(*start)
    b = _vector(*end)
    normal = _unit(_cross(a, b))
    arc = _angle(a, b)

    if normal is None or arc < 1e-12:
        nearest = a if _angle(p, a) <= _angle(p, b) else b
        return _angle(p, nearest) * EARTH_RADIUS_KM, _coordinate(nearest)

    normal_component = _dot(p, normal)
    projected = (
        p[0] - normal_component * normal[0],
        p[1] - normal_component * normal[1],
        p[2] - normal_component * normal[2],
    )
    nearest = _unit(projected)

    if nearest is not None:
        if _dot(nearest, p) < 0:
            nearest = (-nearest[0], -nearest[1], -nearest[2])
        if _angle(a, nearest) + _angle(nearest, b) <= arc + 1e-10:
            return _angle(p, nearest) * EARTH_RADIUS_KM, _coordinate(nearest)

    nearest = a if _angle(p, a) <= _angle(p, b) else b
    return _angle(p, nearest) * EARTH_RADIUS_KM, _coordinate(nearest)


def _ring_contains(point: LatLon, ring: list[list[float]]) -> bool:
    latitude, longitude = point
    inside = False

    for index in range(len(ring) - 1):
        start = (float(ring[index][1]), float(ring[index][0]))
        end = (float(ring[index + 1][1]), float(ring[index + 1][0]))
        distance, _ = distance_to_segment_km(point, start, end)
        if distance <= BOUNDARY_TOLERANCE_KM:
            return True

        start_lon, start_lat = ring[index]
        end_lon, end_lat = ring[index + 1]
        crosses_latitude = (start_lat > latitude) != (end_lat > latitude)
        if crosses_latitude:
            crossing_lon = (end_lon - start_lon) * (latitude - start_lat) / (end_lat - start_lat) + start_lon
            if longitude < crossing_lon:
                inside = not inside

    return inside


def _polygon_covers(point: LatLon, polygon: list[list[list[float]]]) -> bool:
    if not polygon or not _ring_contains(point, polygon[0]):
        return False
    return not any(_ring_contains(point, hole) for hole in polygon[1:])


def _polygons(geometry: dict[str, Any]) -> Iterable[list[list[list[float]]]]:
    geometry_type = geometry.get("type")
    coordinates = geometry.get("coordinates", [])
    if geometry_type == "Polygon":
        yield coordinates
    elif geometry_type == "MultiPolygon":
        yield from coordinates
    else:
        raise ValueError(f"Unsupported country boundary geometry: {geometry_type}")


def point_in_geometry(point: LatLon, geometry: dict[str, Any]) -> bool:
    return any(_polygon_covers(point, polygon) for polygon in _polygons(geometry))


def nearest_boundary_point(point: LatLon, geometry: dict[str, Any]) -> LatLon:
    nearest_point: LatLon | None = None
    nearest_distance = math.inf

    for polygon in _polygons(geometry):
        for ring in polygon:
            for index in range(len(ring) - 1):
                start = (float(ring[index][1]), float(ring[index][0]))
                end = (float(ring[index + 1][1]), float(ring[index + 1][0]))
                distance, candidate = distance_to_segment_km(point, start, end)
                if distance < nearest_distance:
                    nearest_distance = distance
                    nearest_point = candidate

    if nearest_point is None:
        raise ValueError("The country boundary has no line segments")
    return nearest_point


def snap_to_geometry(point: LatLon, geometry: dict[str, Any]) -> tuple[LatLon, bool]:
    if point_in_geometry(point, geometry):
        return point, False
    return nearest_boundary_point(point, geometry), True
