"""HTTP app for exploring locally converted BG Toll passage data."""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import importlib.util
import json
import math
import mimetypes
import os
import re
import secrets
import sys
import threading
import time
from datetime import date
from http import HTTPStatus
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit
from typing import Any

from archive_store import default_store
from route_preview import render_route_preview
from search import (
    DEFAULT_VEHICLE_CLASS,
    MINIMUM_DATES,
    SEARCH_RADIUS_KM,
    VEHICLE_CLASSES,
    SearchError,
)
from search_runtime import run_search

ROOT = Path(__file__).resolve().parent
STATIC_ROOT = (ROOT / "static").resolve()
CHECKPOINTS_PATH = STATIC_ROOT / "data" / "checkpoints.json"
BOUNDARY_PATH = STATIC_ROOT / "data" / "bulgaria.geojson"
SPEED_REPORT_DIR = ROOT / "checkpoint-speed-report"
SPEED_REPORT_TEMPLATE = ROOT / "checkpoint_speed_chart.html"
MAX_BODY_BYTES = 16 * 1024
MAX_ENTRIES = 32
DATE_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}\Z")
TIME_PATTERN = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]\Z")
PUBLIC_HOST_PATTERN = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9]+")
SEARCH_SESSION_COOKIE = "passage_session"
LOCAL_STORE = ROOT / "Historical passages data Parquet"


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as source:
        return json.load(source)


def load_checkpoint_catalog(path: Path = CHECKPOINTS_PATH) -> dict[str, dict[str, Any]]:
    raw = load_json(path)
    if not isinstance(raw, dict):
        raise ValueError("Checkpoint catalog must be a JSON object")

    checkpoints: dict[str, dict[str, Any]] = {}
    for code, checkpoint in raw.items():
        if not isinstance(code, str) or not code.isdigit() or not isinstance(checkpoint, dict):
            continue
        try:
            latitude = float(checkpoint["lat"])
            longitude = float(checkpoint["lon"])
        except (KeyError, TypeError, ValueError):
            continue
        if not (math.isfinite(latitude) and math.isfinite(longitude)):
            continue
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            continue
        checkpoints[code] = {
            "name": str(checkpoint.get("name", code)),
            "lat": latitude,
            "lon": longitude,
        }
    if not checkpoints:
        raise ValueError("Checkpoint catalog contains no usable coordinates")
    return checkpoints


def validate_request(payload: Any) -> tuple[list[dict[str, Any]], int | None]:
    if not isinstance(payload, dict) or "entries" not in payload or set(payload) - {"entries", "vehicle_class"}:
        raise SearchError("invalid_request", "Send an entries array and optionally a vehicle class.", 400)
    vehicle_class = payload.get("vehicle_class", DEFAULT_VEHICLE_CLASS)
    if vehicle_class is not None and (type(vehicle_class) is not int or vehicle_class not in VEHICLE_CLASSES):
        raise SearchError("invalid_vehicle_class", "Choose a vehicle class from 0 to 9, or null for all types.", 400)
    entries = payload["entries"]
    if not isinstance(entries, list) or not 1 <= len(entries) <= MAX_ENTRIES:
        raise SearchError(
            "invalid_entry_count",
            f"Choose between 1 and {MAX_ENTRIES} location points.",
            400,
        )

    validated: list[dict[str, Any]] = []
    seen_dates: set[str] = set()
    seen_points: set[tuple[str, float, float, str | None]] = set()
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict) or not {"lat", "lon", "date"} <= set(entry) <= {"lat", "lon", "date", "time"}:
            raise SearchError(
                "invalid_entry",
                f"Entry {index + 1} must contain latitude, longitude and date.",
                400,
            )
        latitude = entry["lat"]
        longitude = entry["lon"]
        if (
            isinstance(latitude, bool)
            or isinstance(longitude, bool)
            or not isinstance(latitude, (int, float))
            or not isinstance(longitude, (int, float))
        ):
            raise SearchError(
                "invalid_coordinates",
                f"Entry {index + 1} has invalid GPS coordinates.",
                400,
            )
        try:
            latitude = float(latitude)
            longitude = float(longitude)
        except (OverflowError, ValueError) as error:
            raise SearchError(
                "invalid_coordinates",
                f"Entry {index + 1} has invalid GPS coordinates.",
                400,
            ) from error
        if (
            not math.isfinite(latitude)
            or not math.isfinite(longitude)
            or not -90 <= latitude <= 90
            or not -180 <= longitude <= 180
        ):
            raise SearchError(
                "invalid_coordinates",
                f"Entry {index + 1} has invalid GPS coordinates.",
                400,
            )
        date_text = entry["date"]
        if not isinstance(date_text, str) or not DATE_PATTERN.fullmatch(date_text):
            raise SearchError("invalid_date", f"Entry {index + 1} has an invalid date.", 400)
        try:
            parsed_date = date.fromisoformat(date_text)
        except ValueError as error:
            raise SearchError("invalid_date", f"Entry {index + 1} has an invalid date.", 400) from error
        if parsed_date.isoformat() != date_text:
            raise SearchError("invalid_date", f"Entry {index + 1} has an invalid date.", 400)
        local_time = entry.get("time")
        if local_time is not None and (not isinstance(local_time, str) or not TIME_PATTERN.fullmatch(local_time)):
            raise SearchError("invalid_time", f"Entry {index + 1} needs a Bulgarian time from 00:00 to 23:59.", 400)
        point_identity = (date_text, latitude, longitude, local_time)
        if point_identity in seen_points:
            raise SearchError(
                "duplicate_point",
                "This exact date, location and time is already included.",
                400,
                {"date": date_text, "entry": index + 1},
            )
        seen_points.add(point_identity)
        seen_dates.add(date_text)
        validated.append(
            {
                "date": date_text,
                "original": {"lat": latitude, "lon": longitude},
                **({"time": local_time} if local_time is not None else {}),
            }
        )
    if len(seen_dates) < MINIMUM_DATES:
        raise SearchError(
            "insufficient_dates",
            f"Include locations from at least {MINIMUM_DATES} distinct dates.",
            400,
            {"distinct_dates": len(seen_dates), "minimum_dates": MINIMUM_DATES},
        )
    return validated, vehicle_class


class LocalHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 8

    def __init__(
        self,
        store: Path,
        dates: set[date],
        checkpoints: dict[str, dict[str, Any]],
        boundary: dict[str, Any],
        *,
        port: int = 8000,
        public_host: str | None = None,
    ):
        super().__init__(("127.0.0.1", port), RequestHandler)
        self.store = store
        self.dates = dates
        self.checkpoints = checkpoints
        self.boundary = boundary
        self.public_host = public_host
        self.session_secret = secrets.token_bytes(32)
        self.active_searches: set[str] = set()
        self.active_searches_lock = threading.Lock()


class RequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "TrafficExplorer"
    sys_version = ""

    def log_request(self, code: int | str = "-", size: int | str = "-") -> None:
        if self.command == "GET" and code == HTTPStatus.OK and urlsplit(self.path).path == "/health":
            return
        super().log_request(code, size)

    def log_message(self, format: str, *args: Any) -> None:
        # Paths are safe to log; coordinates and search bodies are never logged.
        sys.stderr.write(f"{self.address_string()} - {format % args}\n")

    def _security_headers(self, content_type: str, report_script_hash: str | None) -> None:
        self.send_header("Content-Type", content_type)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "SAMEORIGIN" if report_script_hash else "DENY")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        script_sources = f"'sha256-{report_script_hash}'" if report_script_hash else "'self'"
        frame_ancestors = "'self'" if report_script_hash else "'none'"
        self.send_header(
            "Content-Security-Policy",
            f"default-src 'self'; script-src {script_sources}; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; connect-src 'self'; font-src 'self'; object-src 'none'; "
            f"base-uri 'none'; frame-ancestors {frame_ancestors}; form-action 'self'",
        )

    def _send_bytes(
        self,
        status: int,
        body: bytes,
        content_type: str,
        *,
        no_store: bool = True,
        session_cookie: str | None = None,
        report_script_hash: str | None = None,
    ) -> None:
        self.send_response(status)
        self._security_headers(content_type, report_script_hash)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store" if no_store else "public, max-age=3600")
        if session_cookie is not None:
            self.send_header("Set-Cookie", session_cookie)
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
        self._send_bytes(status, body, "application/json; charset=utf-8")

    def _send_error_json(
        self,
        status: int,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        result: dict[str, Any] = {"error": {"code": code, "message": message}}
        if details:
            result["error"]["details"] = details
        self._send_json(status, result)

    def _validate_host_and_origin(self) -> bool:
        host = self.headers.get("Host", "")
        origin = self.headers.get("Origin")
        if self.server.public_host and host == self.server.public_host:
            return origin in (None, f"https://{self.server.public_host}")

        try:
            parsed_host = urlsplit(f"//{host}")
            host_port = parsed_host.port or 80
        except ValueError:
            return False
        if parsed_host.hostname not in {"127.0.0.1", "localhost"} or host_port != self.server.server_port:
            return False

        if origin is None:
            return True
        try:
            parsed_origin = urlsplit(origin)
        except ValueError:
            return False
        return (
            parsed_origin.scheme == "http"
            and parsed_origin.hostname == parsed_host.hostname
            and (parsed_origin.port or 80) == host_port
            and not parsed_origin.username
            and not parsed_origin.password
        )

    def _is_allowed_fetch_site(self) -> bool:
        fetch_site = self.headers.get("Sec-Fetch-Site")
        return fetch_site in (None, "same-origin", "none")

    def _search_session(self) -> str | None:
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get("Cookie", ""))
        except CookieError:
            return None
        session_cookie = cookie.get(SEARCH_SESSION_COOKIE)
        if session_cookie is None or not re.fullmatch(r"[0-9a-f]{32}\.[0-9a-f]{64}", session_cookie.value):
            return None
        session, signature = session_cookie.value.split(".")
        expected = hmac.digest(self.server.session_secret, session.encode("ascii"), "sha256").hex()
        return session if hmac.compare_digest(signature, expected) else None

    def _make_search_cookie(self) -> str:
        session = secrets.token_hex(16)
        signature = hmac.digest(self.server.session_secret, session.encode("ascii"), "sha256").hex()
        cookie = f"{SEARCH_SESSION_COOKIE}={session}.{signature}; Path=/; HttpOnly; SameSite=Lax"
        if self.headers.get("Host") == self.server.public_host or self.headers.get("X-Forwarded-Proto") == "https":
            cookie += "; Secure"
        return cookie

    def do_GET(self) -> None:
        if not self._validate_host_and_origin() or not self._is_allowed_fetch_site():
            self._send_error_json(HTTPStatus.FORBIDDEN, "forbidden", "The app accepts same-origin requests only.")
            return
        path = urlsplit(self.path).path
        if path == "/health":
            self._send_json(HTTPStatus.OK, {"status": "ok"})
            return
        if path in {"/checkpoint-speeds/", "/checkpoint-speeds/checkpoints.csv"}:
            self._serve_speed_report(path)
            return
        if path in {"/api/search", "/api/route-preview"}:
            self._send_error_json(HTTPStatus.METHOD_NOT_ALLOWED, "method_not_allowed", "Use POST for this endpoint.")
            return
        self._serve_static()

    def do_POST(self) -> None:
        path = urlsplit(self.path).path
        if path not in {"/api/search", "/api/route-preview"}:
            self.close_connection = True
            self._send_error_json(HTTPStatus.NOT_FOUND, "not_found", "Not found.")
            return
        if not self._validate_host_and_origin() or not self._is_allowed_fetch_site():
            self.close_connection = True
            self._send_error_json(HTTPStatus.FORBIDDEN, "forbidden", "The app accepts same-origin requests only.")
            return
        if self.headers.get("Transfer-Encoding"):
            self.close_connection = True
            self._send_error_json(HTTPStatus.BAD_REQUEST, "invalid_body", "Use a bounded JSON request body.")
            return
        content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if content_type != "application/json":
            self.close_connection = True
            self._send_error_json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "invalid_content_type", "Send application/json.")
            return
        try:
            content_length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            self.close_connection = True
            self._send_error_json(HTTPStatus.LENGTH_REQUIRED, "invalid_content_length", "A valid Content-Length is required.")
            return
        if content_length <= 0 or content_length > MAX_BODY_BYTES:
            self.close_connection = True
            self._send_error_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "request_too_large", "The request is too large.")
            return
        try:
            payload = json.loads(self.rfile.read(content_length).decode("utf-8"))
            if path == "/api/route-preview":
                self._serve_route_preview(payload)
                return
            entries, vehicle_class = validate_request(payload)
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_error_json(HTTPStatus.BAD_REQUEST, "invalid_json", "The request body is not valid UTF-8 JSON.")
            return
        except SearchError as error:
            self._send_error_json(error.status, error.code, error.message, error.details)
            return

        session = self._search_session()
        # Preserve compatibility for API clients that do not load the page or use cookies.
        user = f"session:{session}" if session else f"address:{self.client_address[0]}"
        try:
            result = self._search_entries(user, entries, vehicle_class)
            self._send_json(HTTPStatus.OK, result)
        except SearchError as error:
            self._send_error_json(error.status, error.code, error.message, error.details)
        except Exception:
            sys.stderr.write("Search failed due to an unexpected internal error.\n")
            self._send_error_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                "internal_error",
                "The search failed unexpectedly. Please check the server output.",
            )

    def _search_entries(self, user: str, entries: list[dict[str, Any]], vehicle_class: int | None) -> dict[str, Any]:
        server = self.server
        with server.active_searches_lock:
            if user in server.active_searches:
                raise SearchError("search_busy", "You already have a search running. Please wait for it to finish.", 409)
            server.active_searches.add(user)
        start = time.perf_counter()
        try:
            result = run_search(
                server.store, server.dates, server.checkpoints, server.boundary, entries, vehicle_class,
            )
            result["minimum_dates"] = MINIMUM_DATES
            result["minimum_average_score"] = result["minimum_score"] / result["points"]
            result["radius_km"] = SEARCH_RADIUS_KM
            result["elapsed_ms"] = round((time.perf_counter() - start) * 1000)
            return result
        finally:
            with server.active_searches_lock:
                server.active_searches.remove(user)

    def _serve_route_preview(self, payload: Any) -> None:
        if not isinstance(payload, dict) or set(payload) != {"vehicle_key"} or not isinstance(payload["vehicle_key"], str):
            raise SearchError("invalid_vehicle_key", "Send one vehicle key.", 400)
        screenshot = render_route_preview(payload["vehicle_key"])
        self._send_bytes(HTTPStatus.OK, screenshot, "image/png")

    def _serve_speed_report(self, path: str) -> None:
        if path.endswith(".csv"):
            try:
                body = (SPEED_REPORT_DIR / "checkpoints.csv").read_bytes()
            except OSError:
                self._send_error_json(HTTPStatus.SERVICE_UNAVAILABLE, "report_unavailable", "The speed report is unavailable.")
                return
            self._send_bytes(HTTPStatus.OK, body, "text/csv; charset=utf-8")
            return
        try:
            # The standalone report embeds the latest aggregate snapshot. Render it
            # with the current template even if the scanner has not republished yet.
            snapshot = (SPEED_REPORT_DIR / "index.html").read_bytes()
            payload = re.search(rb"^  const report = (\{[^\n]+\});$", snapshot, re.MULTILINE)
            if payload is None:
                raise ValueError("Missing speed report data")
            body = SPEED_REPORT_TEMPLATE.read_bytes().replace(b"/* REPORT DATA */", payload[1])
            script = body.split(b"<script>", 1)[1].split(b"</script>", 1)[0]
            script_hash = base64.b64encode(hashlib.sha256(script).digest()).decode("ascii")
        except (OSError, ValueError, IndexError):
            self._send_error_json(HTTPStatus.SERVICE_UNAVAILABLE, "report_unavailable", "The speed report is unavailable.")
            return
        self._send_bytes(HTTPStatus.OK, body, "text/html; charset=utf-8", report_script_hash=script_hash)

    def _serve_static(self) -> None:
        raw_path = urlsplit(self.path).path
        if raw_path == "/":
            relative = "index.html"
        else:
            try:
                relative = unquote(raw_path.lstrip("/"), errors="strict")
            except UnicodeDecodeError:
                self._send_error_json(HTTPStatus.BAD_REQUEST, "invalid_path", "Invalid URL path.")
                return

        try:
            target = (STATIC_ROOT / relative).resolve(strict=True)
            target.relative_to(STATIC_ROOT)
        except (OSError, ValueError):
            self._send_error_json(HTTPStatus.NOT_FOUND, "not_found", "Not found.")
            return
        if not target.is_file():
            self._send_error_json(HTTPStatus.NOT_FOUND, "not_found", "Not found.")
            return

        try:
            body = target.read_bytes()
        except OSError:
            self._send_error_json(HTTPStatus.SERVICE_UNAVAILABLE, "file_unavailable", "A local app file could not be read.")
            return
        content_type, _ = mimetypes.guess_type(target.name)
        if target.suffix == ".geojson":
            content_type = "application/geo+json"
        if target.suffix == ".js":
            content_type = "text/javascript"
        is_home = target == STATIC_ROOT / "index.html"
        self._send_bytes(
            HTTPStatus.OK,
            body,
            f"{content_type or 'application/octet-stream'}; charset=utf-8",
            no_store=is_home,
            session_cookie=self._make_search_cookie() if is_home and self._search_session() is None else None,
        )


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the local BG Toll Traffic Explorer.")
    parser.add_argument(
        "archive",
        nargs="?",
        default=os.environ.get("BGTOLL_ARCHIVE"),
        type=Path,
        help="Use the converted Parquet directory beside this ZIP (the ZIP itself is not opened).",
    )
    parser.add_argument("--port", type=int, default=8000, help="Local listening port (default: 8000).")
    parser.add_argument("--public-host", type=str.lower, help="Exact HTTPS hostname of a reverse proxy.")
    parser.add_argument("--store", type=Path, help="Parquet directory (default: the local copy beside app.py).")
    arguments = parser.parse_args()
    if arguments.public_host is not None and not PUBLIC_HOST_PATTERN.fullmatch(arguments.public_host):
        parser.error("--public-host must be a hostname without a scheme, port, or path")
    return arguments


def main() -> None:
    arguments = parse_arguments()
    if importlib.util.find_spec("duckdb") is None:
        raise SystemExit("Install DuckDB to use the passage database: pip install -r requirements.txt")
    store = arguments.store or (default_store(arguments.archive) if arguments.archive else LOCAL_STORE)
    store = store.expanduser().resolve()
    if not store.is_dir():
        raise SystemExit(f"Converted passage directory not found: {store}. Use --store to select it.")
    dates = {
        date.fromisoformat(path.name) for path in store.iterdir()
        if DATE_PATTERN.fullmatch(path.name) and (path / "metadata.json").is_file()
    }
    if not dates:
        raise SystemExit(f"No converted passage dates found in {store}.")
    checkpoints = load_checkpoint_catalog()
    boundary_data = load_json(BOUNDARY_PATH)
    features = boundary_data.get("features", [])
    if len(features) != 1 or not isinstance(features[0].get("geometry"), dict):
        raise SystemExit("The bundled Bulgaria boundary is invalid.")
    boundary = features[0]["geometry"]

    server = LocalHTTPServer(
        store, dates, checkpoints, boundary, port=arguments.port, public_host=arguments.public_host,
    )
    print(f"Loaded {len(checkpoints)} checkpoint coordinates.")
    print(f"Loaded {len(dates)} converted dates from {min(dates)} through {max(dates)}.")
    print(f"Using DuckDB to search {store}")
    print(f"Open http://127.0.0.1:{server.server_port}/")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping local server.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
