import json
import unittest
from pathlib import Path

from geography import distance_to_segment_km, point_in_geometry, snap_to_geometry

ROOT = Path(__file__).resolve().parents[1]


class GeographyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = json.loads((ROOT / "static/data/bulgaria.geojson").read_text(encoding="utf-8"))
        cls.geometry = data["features"][0]["geometry"]

    def test_sofia_is_inside_and_does_not_move(self):
        sofia = (42.6977, 23.3219)
        self.assertTrue(point_in_geometry(sofia, self.geometry))
        snapped, adjusted = snap_to_geometry(sofia, self.geometry)
        self.assertEqual(snapped, sofia)
        self.assertFalse(adjusted)

    def test_country_boundary_is_inclusive(self):
        longitude, latitude = self.geometry["coordinates"][0][0]
        boundary_point = (latitude, longitude)
        self.assertTrue(point_in_geometry(boundary_point, self.geometry))
        snapped, adjusted = snap_to_geometry(boundary_point, self.geometry)
        self.assertFalse(adjusted)
        self.assertEqual(snapped, boundary_point)

    def test_offshore_location_snaps_to_the_country_boundary(self):
        offshore = (42.7, 28.6)
        self.assertFalse(point_in_geometry(offshore, self.geometry))
        snapped, adjusted = snap_to_geometry(offshore, self.geometry)
        self.assertTrue(adjusted)
        self.assertTrue(point_in_geometry(snapped, self.geometry))
        self.assertLessEqual(abs(snapped[0]), 90)
        self.assertLessEqual(abs(snapped[1]), 180)

    def test_nearest_point_can_be_in_the_middle_of_a_segment(self):
        distance, nearest = distance_to_segment_km((2.0, 5.0), (0.0, 0.0), (0.0, 10.0))
        self.assertAlmostEqual(nearest[0], 0.0, places=8)
        self.assertAlmostEqual(nearest[1], 5.0, places=8)
        self.assertGreater(distance, 200)


if __name__ == "__main__":
    unittest.main()
