import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "static" / "data"


def load_feature_collection(filename):
    collection = json.loads((DATA / filename).read_text(encoding="utf-8"))
    if collection.get("type") != "FeatureCollection":
        raise AssertionError(f"{filename} is not a GeoJSON FeatureCollection")
    return collection["features"]


class LocalMapDataTests(unittest.TestCase):
    def test_major_roads_include_motorways_and_main_routes(self):
        features = load_feature_collection("major-roads.geojson")
        highway_types = {
            feature["properties"]["highway"]
            for feature in features
        }

        self.assertTrue({"motorway", "trunk", "primary"} <= highway_types)
        self.assertGreater(len(features), 100)
        for feature in features:
            self.assertIn(feature["geometry"]["type"], {"LineString", "MultiLineString"})

    def test_major_city_labels_include_bulgarias_largest_cities(self):
        features = load_feature_collection("major-cities.geojson")
        names = {feature["properties"]["name"] for feature in features}

        self.assertTrue({"Sofia", "Plovdiv", "Varna", "Burgas"} <= names)
        self.assertGreaterEqual(len(features), 40)
        for feature in features:
            self.assertIn(feature["properties"]["place"], {"city", "town"})
            longitude, latitude = feature["geometry"]["coordinates"]
            self.assertTrue(21.7 <= longitude <= 29.2)
            self.assertTrue(40.5 <= latitude <= 45.2)


if __name__ == "__main__":
    unittest.main()
