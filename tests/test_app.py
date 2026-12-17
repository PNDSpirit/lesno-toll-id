import json
import subprocess
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from search import SearchError
from search_runtime import run_search
from app import LocalHTTPServer, RequestHandler, validate_request


class RequestOriginTests(unittest.TestCase):
    def test_only_the_configured_https_host_is_allowed_in_shared_mode(self):
        handler = object.__new__(RequestHandler)
        handler.server = SimpleNamespace(server_port=8001, public_host="passage.example.com")
        for host, origin, allowed in (
            ("passage.example.com", None, True),
            ("passage.example.com", "https://passage.example.com", True),
            ("passage.example.com", "http://passage.example.com", False),
            ("passage.example.com", "https://unrelated.example.com", False),
            ("unrelated.example.com", None, False),
            ("127.0.0.1:8001", "http://127.0.0.1:8001", True),
        ):
            with self.subTest(host=host, origin=origin):
                handler.headers = {"Host": host}
                if origin is not None:
                    handler.headers["Origin"] = origin
                self.assertEqual(handler._validate_host_and_origin(), allowed)


class SearchConcurrencyTests(unittest.TestCase):
    def test_browser_sessions_search_in_parallel_but_not_twice_from_the_same_session(self):
        body = json.dumps({
            "entries": [{"lat": 42.7, "lon": 23.4, "date": f"2024-01-{day:02d}"} for day in range(1, 5)],
        })
        first_started = threading.Event()
        second_started = threading.Event()
        release = threading.Event()

        def fake_search(*args):
            (second_started if first_started.is_set() else first_started).set()
            release.wait(5)
            return {"backend": "duckdb", "minimum_score": 200, "points": 4}

        def request(method, path, cookie=None, data=None):
            headers = {"Content-Type": "application/json"}
            if cookie is not None:
                headers["Cookie"] = cookie
            with closing(HTTPConnection("127.0.0.1", server.server_port, timeout=5)) as conn:
                conn.request(method, path, data, headers)
                response = conn.getresponse()
                return response.status, response.getheader("Set-Cookie"), response.read()

        with LocalHTTPServer(Path("unused"), set(), {}, {}, port=0) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                first = request("GET", "/")[1].split(";")[0]
                second = request("GET", "/")[1].split(";")[0]
                self.assertNotEqual(first, second)
                self.assertIsNone(request("GET", "/", first)[1])
                with patch("app.run_search", side_effect=fake_search), ThreadPoolExecutor(max_workers=2) as pool:
                    first_request = pool.submit(request, "POST", "/api/search", first, body)
                    try:
                        self.assertTrue(first_started.wait(3))
                        duplicate = request("POST", "/api/search", first, body)
                        self.assertEqual(duplicate[0], 409)
                        self.assertEqual(json.loads(duplicate[2])["error"]["code"], "search_busy")
                        other_request = pool.submit(request, "POST", "/api/search", second, body)
                        self.assertTrue(second_started.wait(3))
                    finally:
                        release.set()
                    self.assertEqual(first_request.result()[0], 200)
                    self.assertEqual(other_request.result()[0], 200)
            finally:
                server.shutdown()
                thread.join()

    def test_search_timeout_scales_with_points_and_caps_at_300_seconds(self):
        for points, expected in ((4, 80), (32, 300)):
            with self.subTest(points=points), patch(
                "search_runtime.subprocess.run", side_effect=subprocess.TimeoutExpired("search worker", expected),
            ) as worker:
                with self.assertRaises(SearchError) as timeout:
                    run_search(Path("unused"), set(), {}, {}, [{}] * points, 1)
                self.assertEqual(timeout.exception.code, "search_timeout")
                self.assertEqual(timeout.exception.details["seconds"], expected)
                self.assertEqual(worker.call_args.kwargs["timeout"], expected)


class RequestValidationTests(unittest.TestCase):
    def valid_entries(self):
        return [
            {"lat": 42.7, "lon": 23.4, "date": f"2024-01-{day:02d}"}
            for day in range(1, 5)
        ]

    def test_accepts_four_distinct_valid_utc_dates(self):
        entries, vehicle_class = validate_request({"entries": self.valid_entries()})
        self.assertEqual(len(entries), 4)
        self.assertEqual(entries[0]["date"], "2024-01-01")
        self.assertEqual(vehicle_class, 1)

    def test_accepts_multiple_different_points_on_the_same_date(self):
        entries = self.valid_entries()
        entries.append({"lat": 42.8, "lon": 23.5, "date": entries[0]["date"]})
        validated, _ = validate_request({"entries": entries})
        self.assertEqual(len(validated), 5)

    def test_accepts_distinct_times_at_the_same_point(self):
        entries = self.valid_entries()
        entries[0]["time"] = "00:00"
        entries.append(dict(entries[0], time="23:59"))
        validated, _ = validate_request({"entries": entries})
        self.assertEqual([validated[0]["time"], validated[-1]["time"]], ["00:00", "23:59"])
        self.assertNotIn("time", validated[1])

    def test_rejects_invalid_time(self):
        for invalid in ("24:00", "12:60", "8:15", 800):
            with self.subTest(invalid=invalid):
                entries = self.valid_entries()
                entries[0]["time"] = invalid
                with self.assertRaisesRegex(SearchError, "00:00 to 23:59"):
                    validate_request({"entries": entries})

    def test_accepts_motorcycles_and_all_vehicle_types(self):
        for selected in (0, None):
            with self.subTest(selected=selected):
                _, vehicle_class = validate_request({"entries": self.valid_entries(), "vehicle_class": selected})
                self.assertEqual(vehicle_class, selected)

    def test_rejects_invalid_vehicle_classes(self):
        for selected in (True, "1", 1.0, -1, 10, []):
            with self.subTest(selected=selected):
                with self.assertRaisesRegex(SearchError, "Choose a vehicle class"):
                    validate_request({"entries": self.valid_entries(), "vehicle_class": selected})

    def test_requires_four_distinct_dates_even_if_there_are_four_points(self):
        entries = self.valid_entries()
        entries[-1]["date"] = entries[-2]["date"]
        entries[-1]["lat"] += 0.1
        with self.assertRaisesRegex(SearchError, "at least 4 distinct"):
            validate_request({"entries": entries})

    def test_rejects_duplicate_location_on_the_same_date(self):
        entries = self.valid_entries()
        entries.append(dict(entries[0]))
        with self.assertRaisesRegex(SearchError, "date, location and time is already included"):
            validate_request({"entries": entries})

    def test_rejects_out_of_range_coordinates(self):
        entries = self.valid_entries()
        entries[0]["lon"] = 181
        with self.assertRaisesRegex(SearchError, "invalid GPS coordinates"):
            validate_request({"entries": entries})

    def test_rejects_unrepresentably_large_coordinates(self):
        entries = self.valid_entries()
        entries[0]["lat"] = 10**400
        with self.assertRaisesRegex(SearchError, "invalid GPS coordinates"):
            validate_request({"entries": entries})

    def test_rejects_more_than_the_request_limit(self):
        entries = self.valid_entries() * 9
        with self.assertRaisesRegex(SearchError, "between 1 and 32"):
            validate_request({"entries": entries})


if __name__ == "__main__":
    unittest.main()
