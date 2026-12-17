import csv
import io
import math
import tempfile
import unittest
import zipfile
from datetime import date, timedelta
from pathlib import Path

from geography import EARTH_RADIUS_KM
from search import (
    _read_daily_best,
    archive_date_index,
    nearby_checkpoint_scores,
    search_archive,
)

CSV_HEADER = [
    "id",
    "type",
    "enforcementPositionId",
    "detectionTimestampUtc",
    "fusionRelevantNationality",
    "fusionRelevantLicensePlate",
    "measuredVehicleClass",
]


def make_csv(code, vehicles, day):
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(CSV_HEADER)
    for country, plate, *vehicle_class in vehicles:
        timestamp = f"{day.month:02d}/{day.day:02d}/{day.year} 12:00:00"
        writer.writerow(["event", "ENF", code, timestamp, country, plate, *(vehicle_class or [1])])
    return output.getvalue().encode("utf-8")


def make_daily_zip(rows_by_code, day):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_STORED) as daily:
        for code, rows in rows_by_code.items():
            daily.writestr(f"{day.year}_{day.month}_{day.day}_{code}.csv", make_csv(code, rows, day))
    return output.getvalue()


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.archive_path = Path(self.temporary_directory.name) / "passages.zip"
        self.cache_root = Path(self.temporary_directory.name) / "passages"
        self.days = [date(2024, 1, 10) + timedelta(days=offset) for offset in range(4)]

    def tearDown(self):
        self.temporary_directory.cleanup()

    def write_outer_archive(self, contents):
        with zipfile.ZipFile(self.archive_path, "w", compression=zipfile.ZIP_STORED) as outer:
            for name, payload in contents:
                outer.writestr(name, payload)

    @staticmethod
    def path_for(day):
        return f"{day.year}/{day.month:02d}/{day.year}_{day.month}_{day.day}.zip"

    def test_archive_index_ignores_identical_misfiled_duplicate(self):
        day = date(2025, 11, 30)
        payload = make_daily_zip({"10191": [("BG", "1" * 16)]}, day)
        self.write_outer_archive(
            [
                (self.path_for(day), payload),
                ("2025/12/2025_11_30.zip", payload),
            ]
        )
        index, conflicts = archive_date_index(self.archive_path)
        self.assertEqual(conflicts, set())
        self.assertEqual(index[day].filename, self.path_for(day))

    def test_conflicting_duplicate_is_reported(self):
        day = date(2025, 11, 30)
        self.write_outer_archive(
            [
                (self.path_for(day), make_daily_zip({"10191": [("BG", "1" * 16)]}, day)),
                ("2025/12/2025_11_30.zip", make_daily_zip({"10191": [("BG", "2" * 16)]}, day)),
            ]
        )
        index, conflicts = archive_date_index(self.archive_path)
        self.assertNotIn(day, index)
        self.assertEqual(conflicts, {day})

    def test_parabolic_distance_score_matches_the_requested_points(self):
        distances = {"near": 0, "quarter": 25, "edge": 100, "outside": 101}
        checkpoints = {
            code: {"lat": 0.0, "lon": math.degrees(distance / EARTH_RADIUS_KM)}
            for code, distance in distances.items()
        }
        scores = nearby_checkpoint_scores((0.0, 0.0), checkpoints)
        self.assertAlmostEqual(scores["near"], 100)
        self.assertAlmostEqual(scores["quarter"], 50)
        self.assertAlmostEqual(scores["edge"], 0)
        self.assertNotIn("outside", scores)

    def test_search_uses_per_point_max_and_includes_exact_cutoff(self):
        at_25_km = math.degrees(25 / EARTH_RADIUS_KM)
        at_26_km = math.degrees(26 / EARTH_RADIUS_KM)
        checkpoints = {
            "10191": {"lat": 0.0, "lon": 0.0},
            "10192": {"lat": 0.0, "lon": at_25_km},
            "10193": {"lat": 0.0, "lon": at_26_km},
            "10194": {"lat": 0.0, "lon": math.degrees(150 / EARTH_RADIUS_KM)},
        }
        exact_cutoff = "1" * 16
        below_cutoff = "2" * 16
        missed_once = "3" * 16
        outside_radius = "4" * 16

        contents = []
        for offset, day in enumerate(self.days):
            rows = {
                "10192": [("BG", exact_cutoff)],
                "10193": [("BG", below_cutoff)],
                "10194": [("BG", outside_radius)],
            }
            if offset < 3:
                rows["10191"] = [("BG", missed_once)]
            contents.append((self.path_for(day), make_daily_zip(rows, day)))
        self.write_outer_archive(contents)
        index, conflicts = archive_date_index(self.archive_path)

        result = search_archive(
            self.archive_path,
            self.cache_root,
            index,
            conflicts,
            checkpoints,
            [
                {
                    "date": day.isoformat(),
                    "effective": {"lat": 0.0, "lon": 0.0},
                }
                for day in self.days
            ],
        )

        self.assertEqual(result["minimum_score"], 200)
        self.assertEqual(result["maximum_score"], 400)
        self.assertEqual(result["dates"], 4)
        self.assertEqual(result["points"], 4)
        self.assertEqual(result["observed"], 3)
        self.assertEqual(result["candidates"], 2)
        self.assertEqual(
            result["candidate_scores"],
            [
                {"country": "BG", "pseudonym": missed_once, "points": 300.0},
                {"country": "BG", "pseudonym": exact_cutoff, "points": 200.0},
            ],
        )
        self.assertEqual(len(result["coverage"]), 4)
        self.assertEqual(result["coverage"][0]["scanned_csv_files"], 3)
        self.assertEqual(result["coverage"][0]["cache_hits"], 0)
        self.assertEqual(result["coverage"][0]["extracted_csv_files"], 3)
        self.assertEqual(result["coverage"][0]["total_csv_files"], 4)
        self.assertEqual(result["coverage"][0]["nearby_csv_files"], 3)
        cached_names = {
            path.name for path in (self.cache_root / "2024" / "01").glob("*.csv")
        }
        self.assertNotIn("2024_1_10_10194.csv", cached_names)

        cached_file = self.cache_root / "2024" / "01" / "2024_1_10_10191.csv"
        self.assertTrue(cached_file.is_file())
        cached_contents = cached_file.read_bytes()
        second_result = search_archive(
            self.archive_path,
            self.cache_root,
            index,
            conflicts,
            checkpoints,
            [
                {"date": day.isoformat(), "effective": {"lat": 0.0, "lon": 0.0}}
                for day in self.days
            ],
        )
        self.assertEqual(second_result["candidates"], result["candidates"])
        self.assertEqual(second_result["coverage"][0]["cache_hits"], 3)
        self.assertEqual(second_result["coverage"][0]["extracted_csv_files"], 0)
        self.assertEqual(cached_file.read_bytes(), cached_contents)

        cached_file.write_bytes(b"x" * (len(cached_contents) + 1))
        repaired_result = search_archive(
            self.archive_path,
            self.cache_root,
            index,
            conflicts,
            checkpoints,
            [
                {"date": day.isoformat(), "effective": {"lat": 0.0, "lon": 0.0}}
                for day in self.days
            ],
        )
        self.assertEqual(repaired_result["candidates"], result["candidates"])
        self.assertEqual(repaired_result["coverage"][0]["cache_hits"], 2)
        self.assertEqual(repaired_result["coverage"][0]["extracted_csv_files"], 1)
        self.assertEqual(cached_file.read_bytes(), cached_contents)

    def test_multiple_points_on_one_date_score_independently(self):
        distance_50_km = math.degrees(50 / EARTH_RADIUS_KM)
        checkpoints = {
            "10191": {"lat": 0.0, "lon": 0.0},
            "10192": {"lat": 0.0, "lon": distance_50_km},
        }
        pseudonym = "5" * 16
        contents = [
            (
                self.path_for(day),
                make_daily_zip(
                    {
                        "10191": [("BG", pseudonym)],
                        "10192": [("BG", pseudonym)],
                    },
                    day,
                ),
            )
            for day in self.days
        ]
        self.write_outer_archive(contents)
        index, conflicts = archive_date_index(self.archive_path)
        entries = [
            {
                "date": day.isoformat(),
                "effective": {"lat": 0.0, "lon": 0.0},
            }
            for day in self.days
        ]
        entries.insert(
            1,
            {
                "date": self.days[0].isoformat(),
                "effective": {"lat": 0.0, "lon": distance_50_km},
            },
        )

        result = search_archive(
            self.archive_path,
            self.cache_root,
            index,
            conflicts,
            checkpoints,
            entries,
        )

        self.assertEqual(result["dates"], 4)
        self.assertEqual(result["points"], 5)
        self.assertEqual(result["minimum_score"], 250)
        self.assertEqual(result["maximum_score"], 500)
        self.assertEqual(result["observed"], 1)
        self.assertEqual(result["candidates"], 1)
        self.assertEqual(
            result["candidate_scores"],
            [{"country": "BG", "pseudonym": pseudonym, "points": 500.0}],
        )
        self.assertEqual(len(result["coverage"]), 4)
        self.assertEqual(result["coverage"][0]["locations"], 2)
        self.assertEqual(result["coverage"][0]["nearby_csv_files"], 2)
        self.assertEqual(result["coverage"][0]["scanned_csv_files"], 2)

    def test_point_best_score_is_maximum_not_sum(self):
        key = ("BG", "1" * 16)
        day = date(2024, 1, 10)
        payload = make_daily_zip(
            {
                "10191": [key],
                "10192": [key],
            },
            day,
        )
        self.write_outer_archive([(self.path_for(day), payload)])
        with zipfile.ZipFile(self.archive_path, "r") as outer:
            daily_info = outer.getinfo(self.path_for(day))
            daily_best, _ = _read_daily_best(
                outer,
                daily_info,
                [{"10191": 100.0, "10192": 50.0}],
                self.cache_root,
                day,
                {"10191", "10192"},
            )
        self.assertEqual(daily_best[0][key], 100.0)

    def test_vehicle_class_filters_each_observation_before_scoring(self):
        mixed = "1" * 16
        unknown = "2" * 16
        day = self.days[0]
        payload = make_daily_zip(
            {
                "10191": [("BG", mixed, 0), ("BG", unknown, "")],
                "10192": [("BG", mixed, 0), ("BG", mixed, 1)],
            },
            day,
        )
        self.write_outer_archive([(self.path_for(day), payload)])
        with zipfile.ZipFile(self.archive_path, "r") as outer:
            daily_info = outer.getinfo(self.path_for(day))
            for vehicle_class, expected in (
                (1, {("BG", mixed): 50.0}),
                (0, {("BG", mixed): 100.0}),
                (None, {("BG", mixed): 100.0, ("BG", unknown): 100.0}),
            ):
                with self.subTest(vehicle_class=vehicle_class):
                    best, _ = _read_daily_best(
                        outer,
                        daily_info,
                        [{"10191": 100.0, "10192": 50.0}],
                        self.cache_root,
                        day,
                        vehicle_class=vehicle_class,
                    )
                    self.assertEqual(best, [expected])


if __name__ == "__main__":
    unittest.main()
