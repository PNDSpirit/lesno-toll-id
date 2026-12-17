import csv
import importlib.util
import io
import json
import math
import tempfile
import unittest
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path

from archive_store import PASSAGES, convert_day, partition_path, read_partition
from geography import EARTH_RADIUS_KM
from indexed_search import bulgarian_time_window, search_index
from search import SearchError, archive_date_index, search_archive
from test_search import CSV_HEADER, make_daily_zip


class BulgarianTimeTests(unittest.TestCase):
    def test_spring_gap_and_fall_repeated_minute(self):
        with self.assertRaisesRegex(SearchError, "clocks change"):
            bulgarian_time_window(date(2024, 3, 31), "03:30")
        start, end, first, second = bulgarian_time_window(date(2024, 10, 27), "03:30")
        self.assertEqual(end - start, timedelta(hours=25))
        self.assertEqual(first, datetime(2024, 10, 27, 0, 30))
        self.assertEqual(second, datetime(2024, 10, 27, 1, 30))


@unittest.skipUnless(importlib.util.find_spec("duckdb"), "DuckDB is not installed")
class ArchiveStoreTests(unittest.TestCase):
    def test_mixed_search_counts_qualified_matches_and_fills_top_ten(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "archive.zip"
            store = root / "parquet"
            days = [date(2024, 1, 10) + timedelta(days=i) for i in range(4)]
            weak_keys = [f"{number:016X}" for number in range(1, 13)]
            rows = {
                "10191": [("BG", "1" * 16, 1)],
                "10192": [("BG", "2" * 16, 1)],
                "10193": [("BG", key, 1) for key in weak_keys],
            }
            with zipfile.ZipFile(archive, "w") as outer:
                for day in days:
                    outer.writestr(f"2024/01/2024_1_{day.day}.zip", make_daily_zip(rows, day))
            index, _ = archive_date_index(archive)
            for day, member in index.items():
                convert_day(archive, store, day, member, scratch_root=root)

            checkpoints = {
                f"1019{index}": {"lat": 0.0, "lon": math.degrees(km / EARTH_RADIUS_KM)}
                for index, km in enumerate((0, 25, 30), start=1)
            }
            entries = [{"date": str(day), "effective": {"lat": 0.0, "lon": 0.0}} for day in days]
            for entry in entries[:2]:
                entry["time"] = "14:00"
            result = search_index(store, set(index), checkpoints, entries, vehicle_class=1)
            self.assertEqual(result["maximum_score"], 800)
            self.assertEqual(result["minimum_score"], 400)
            self.assertEqual(result["observed"], 14)
            self.assertEqual(result["candidates"], 2)
            self.assertFalse(result["candidate_scores_truncated"])
            self.assertEqual(
                [(row["pseudonym"], row["points"]) for row in result["candidate_scores"]],
                [("1" * 16, 800), ("2" * 16, 400)] + [(key, 361.82) for key in weak_keys[:8]],
            )

            for checkpoint in checkpoints.values():
                checkpoint["lon"] = 0.0
            result = search_index(store, set(index), checkpoints, entries, vehicle_class=1)
            self.assertEqual(result["candidates"], 14)
            self.assertEqual(len(result["candidate_scores"]), 14)

    def test_timed_scoring_uses_both_utc_partitions_and_best_observation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "archive.zip"
            store = root / "parquet"
            previous, day = date(2024, 7, 9), date(2024, 7, 10)
            with zipfile.ZipFile(archive, "w") as outer:
                for archive_day, detections in (
                    (previous, [
                        ("20:59:59", "4"), ("21:00:39", "1"), ("21:30:00", "6"),
                        ("22:00:00", "7"), ("22:01:00", "8"),
                    ]),
                    (day, [("03:00:00", "2"), ("09:00:00", "3"), ("12:00:00", "1"), ("21:00:00", "5")]),
                ):
                    stream = io.StringIO(newline="")
                    writer = csv.writer(stream)
                    writer.writerow(CSV_HEADER)
                    for clock, key in detections:
                        writer.writerow(["event", "ENF", "10191", f"{archive_day:%m/%d/%Y} {clock}", "BG", key * 16, 1])
                    daily_content = io.BytesIO()
                    with zipfile.ZipFile(daily_content, "w") as daily:
                        daily.writestr(f"2024_7_{archive_day.day}_10191.csv", stream.getvalue())
                    outer.writestr(f"2024/07/2024_7_{archive_day.day}.zip", daily_content.getvalue())
            index, conflicts = archive_date_index(archive)
            for archive_day, member in index.items():
                convert_day(archive, store, archive_day, member, scratch_root=root)
            entries = [{"date": str(day), "time": "00:00", "effective": {"lat": 0.0, "lon": 0.0}}]
            result = search_index(store, set(index), {"10191": {"lat": 0.0, "lon": 0.0}}, entries, vehicle_class=1)
            self.assertEqual(result["maximum_score"], 300)
            self.assertEqual(result["observed"], 6)
            self.assertEqual(result["candidates"], 5)
            self.assertEqual(
                [(row["pseudonym"], row["points"]) for row in result["candidate_scores"]],
                [("1" * 16, 300), ("6" * 16, 250), ("7" * 16, 200), ("8" * 16, 199.85), ("2" * 16, 154.55),
                 ("3" * 16, 100)],
            )
            entries[0]["time"] = "01:00"
            result = search_index(store, set(index), {"10191": {"lat": 0.0, "lon": 0.0}}, entries, vehicle_class=1)
            scores = {row["pseudonym"]: row["points"] for row in result["candidate_scores"]}
            self.assertEqual(scores["1" * 16], 200)
            self.assertEqual(scores["6" * 16], 250)

    def test_import_preserves_passages_and_index_matches_zip_search(self):
        import duckdb

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "archive.zip"
            store = root / "parquet"
            days = [date(2024, 1, 10) + timedelta(days=i) for i in range(4)]
            car = "FEDCBA9876543210"
            motorcycle = "0000000000000001"
            rows = {
                "10191": [("BG", car, 1), ("BG", car, 1), ("BG", motorcycle, 0), ("BG", "0" * 16, "")],
                "10192": [("BG", car, 0)],
            }
            with zipfile.ZipFile(archive, "w") as outer:
                for day in days:
                    outer.writestr(f"2024/01/2024_1_{day.day}.zip", make_daily_zip(rows, day))
            index, conflicts = archive_date_index(archive)
            for day in days:
                metadata, added = convert_day(archive, store, day, index[day], scratch_root=root)
                self.assertTrue(added)
                self.assertEqual(metadata["passages"], 5)
                self.assertEqual(set(metadata["bytes"]), {PASSAGES})
                self.assertFalse((partition_path(store, day) / "observations.parquet").exists())
                self.assertEqual(read_partition(store, day, index[day]), metadata)
            manifest = partition_path(store, days[0]) / "metadata.json"
            legacy = json.loads(manifest.read_text())
            legacy["bytes"]["observations.parquet"] = 100
            manifest.write_text(json.dumps(legacy))
            self.assertFalse(convert_day(archive, store, days[0], index[days[0]])[1])
            with duckdb.connect() as db:
                row = db.execute("""
                    SELECT count(*), count(timestamp_utc), count(vehicle_id), max(vehicle_id)
                    FROM read_parquet(?)
                """, [str(partition_path(store, days[0]) / PASSAGES)]).fetchone()
            self.assertEqual(row, (5, 5, 4, int(car, 16)))

            lon = math.degrees(50 / EARTH_RADIUS_KM)
            checkpoints = {"10191": {"lat": 0.0, "lon": 0.0}, "10192": {"lat": 0.0, "lon": lon}}
            entries = [{"date": str(day), "effective": {"lat": 0.0, "lon": 0.0}} for day in days]
            entries.insert(1, {"date": str(days[0]), "effective": {"lat": 0.0, "lon": lon}})
            for vehicle_class in (1, 0, None):
                with self.subTest(vehicle_class=vehicle_class):
                    expected = search_archive(archive, root / "csv", index, conflicts, checkpoints, entries,
                                              vehicle_class=vehicle_class)
                    actual = search_index(store, set(index), checkpoints, entries, vehicle_class=vehicle_class)
                    self.assertIsNotNone(actual)
                    for field in ("observed", "candidates", "minimum_score", "maximum_score"):
                        self.assertEqual(actual[field], expected[field])
                    self.assertEqual(actual["candidate_scores"][:actual["candidates"]], expected["candidate_scores"])
            self.assertIsNone(search_index(root / "absent", set(index), checkpoints, entries, vehicle_class=1))


if __name__ == "__main__":
    unittest.main()
