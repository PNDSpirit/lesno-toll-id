"""On-demand search of the nested daily ZIPs in the BG Toll archive."""

from __future__ import annotations

import csv
import math
import os
import re
import shutil
import tempfile
import zipfile
import zlib
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any

from geography import haversine_km

MINIMUM_DATES = 4
SEARCH_RADIUS_KM = 100.0
MINIMUM_MATCH_FRACTION = 0.5
DEFAULT_VEHICLE_CLASS = 1
VEHICLE_CLASSES = range(10)
CANDIDATE_TABLE_LIMIT = 5000
PLATE_PATTERN = re.compile(r"[0-9a-fA-F]{16}\Z")
DAILY_MEMBER_PATTERN = re.compile(r"(?P<year>\d{4})_(?P<month>\d{1,2})_(?P<day>\d{1,2})\.zip\Z")
CSV_CODE_PATTERN = re.compile(r"_(?P<code>\d{5,6})\.csv\Z", re.IGNORECASE)


class SearchError(Exception):
    def __init__(self, code: str, message: str, status: int = 422, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.details = details or {}


def archive_date_index(archive_path: str | Path) -> tuple[dict[date, zipfile.ZipInfo], set[date]]:
    """Index daily ZIP members; ignore identical duplicates and flag conflicting ones."""
    candidates: dict[date, list[zipfile.ZipInfo]] = defaultdict(list)

    with zipfile.ZipFile(archive_path, "r") as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            match = DAILY_MEMBER_PATTERN.fullmatch(Path(info.filename).name)
            if not match:
                continue
            try:
                member_date = date(
                    int(match.group("year")),
                    int(match.group("month")),
                    int(match.group("day")),
                )
            except ValueError:
                continue
            if not info.filename.startswith(f"{member_date.year}/"):
                continue
            candidates[member_date].append(info)

    indexed: dict[date, zipfile.ZipInfo] = {}
    conflicts: set[date] = set()
    for member_date, infos in candidates.items():
        signatures = {(info.CRC, info.file_size) for info in infos}
        if len(signatures) > 1:
            conflicts.add(member_date)
            continue
        canonical_name = (
            f"{member_date.year}/{member_date.month:02d}/"
            f"{member_date.year}_{member_date.month}_{member_date.day}.zip"
        )
        canonical = [info for info in infos if info.filename == canonical_name]
        indexed[member_date] = canonical[0] if canonical else infos[0]

    return indexed, conflicts


def nearby_checkpoint_scores(
    point: tuple[float, float],
    checkpoints: dict[str, dict[str, Any]],
) -> dict[str, float]:
    scores: dict[str, float] = {}
    for code, checkpoint in checkpoints.items():
        distance = haversine_km(point, (float(checkpoint["lat"]), float(checkpoint["lon"])))
        if distance <= SEARCH_RADIUS_KM + 1e-9:
            distance_fraction = min(1.0, distance / SEARCH_RADIUS_KM)
            # Distance is quadratic in the fraction of the base score lost.
            scores[code] = SEARCH_RADIUS_KM * (1 - math.sqrt(distance_fraction))
    return scores


def entry_checkpoint_scores(
    entry: dict[str, Any], checkpoints: dict[str, dict[str, Any]], point_number: int,
) -> dict[str, float]:
    point = (entry["effective"]["lat"], entry["effective"]["lon"])
    scores = nearby_checkpoint_scores(point, checkpoints)
    if not scores:
        raise SearchError(
            "no_nearby_checkpoints",
            f"No mapped checkpoints are within 100 km of point {point_number} on {entry['date']}.",
            422,
            {"date": entry["date"], "point": point_number},
        )
    return scores


def available_archive_member(
    day: date, date_index: dict[date, zipfile.ZipInfo], conflicts: set[date],
) -> zipfile.ZipInfo | None:
    if day in conflicts:
        raise SearchError(
            "conflicting_duplicate_archive",
            f"The archive contains conflicting files for {day}.",
            409,
            {"date": day.isoformat()},
        )
    return date_index.get(day)


def merge_point_scores(totals: dict[tuple[str, str], float], point_best: dict[tuple[str, str], float]) -> None:
    for key, score in point_best.items():
        totals[key] = totals.get(key, 0.0) + score


def _private_cache_directory(path: Path) -> None:
    if path.is_symlink():
        raise OSError("The extracted data cache must not use a symbolic link.")
    path.mkdir(mode=0o700, exist_ok=True)
    if not path.is_dir():
        raise OSError("The extracted data cache path is not a directory.")
    os.chmod(path, 0o700)


def _ensure_extracted_csv(
    daily_archive: zipfile.ZipFile,
    info: zipfile.ZipInfo,
    cache_root: Path,
    entry_date: date,
) -> tuple[Path, bool]:
    year_directory = cache_root / f"{entry_date.year:04d}"
    month_directory = year_directory / f"{entry_date.month:02d}"
    cache_path = month_directory / Path(info.filename).name
    try:
        _private_cache_directory(cache_root)
        _private_cache_directory(year_directory)
        _private_cache_directory(month_directory)
        if cache_path.is_file() and not cache_path.is_symlink():
            if cache_path.stat().st_size == info.file_size:
                os.chmod(cache_path, 0o600)
                return cache_path, True

        temporary_path: Path | None = None
        try:
            with daily_archive.open(info, "r") as source:
                with tempfile.NamedTemporaryFile(
                    mode="wb",
                    prefix=f".{cache_path.name}.",
                    suffix=".part",
                    dir=month_directory,
                    delete=False,
                ) as destination:
                    temporary_path = Path(destination.name)
                    shutil.copyfileobj(source, destination, length=1024 * 1024)

            if temporary_path.stat().st_size != info.file_size:
                raise zipfile.BadZipFile("Extracted CSV size does not match the ZIP directory.")
            os.replace(temporary_path, cache_path)
            temporary_path = None
            os.chmod(cache_path, 0o600)
            return cache_path, False
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)
    except OSError as error:
        raise SearchError(
            "cache_unavailable",
            "Could not read or write the extracted CSV cache beside the archive. Check drive access and free space.",
            503,
        ) from error
    except (EOFError, zipfile.BadZipFile, RuntimeError, zlib.error) as error:
        raise SearchError(
            "corrupt_archive_data",
            "A selected checkpoint CSV could not be extracted.",
            422,
        ) from error


def _read_daily_best(
    outer_archive: zipfile.ZipFile,
    daily_info: zipfile.ZipInfo,
    point_checkpoint_scores: list[dict[str, float]],
    cache_root: Path,
    entry_date: date,
    mapped_codes: set[str] | None = None,
    vehicle_class: int | None = DEFAULT_VEHICLE_CLASS,
) -> tuple[list[dict[tuple[str, str], float]], dict[str, int]]:
    class_filter = None if vehicle_class is None else str(vehicle_class)
    daily_best_per_point: list[dict[tuple[str, str], float]] = [
        {} for _ in point_checkpoint_scores
    ]
    metrics = {
        "total_csv_files": 0,
        "mapped_csv_files": 0,
        "nearby_csv_files": 0,
        "scanned_csv_files": 0,
        "cache_hits": 0,
        "extracted_csv_files": 0,
        "rows_read": 0,
        "invalid_rows": 0,
    }

    try:
        with outer_archive.open(daily_info, "r") as daily_stream:
            with zipfile.ZipFile(daily_stream, "r") as daily_archive:
                csv_infos = [
                    info
                    for info in daily_archive.infolist()
                    if not info.is_dir() and info.filename.lower().endswith(".csv")
                ]
                metrics["total_csv_files"] = len(csv_infos)
                codes = [
                    (info, CSV_CODE_PATTERN.search(Path(info.filename).name))
                    for info in csv_infos
                ]
                nearby_codes = {
                    code
                    for checkpoint_scores in point_checkpoint_scores
                    for code in checkpoint_scores
                }
                available_codes = mapped_codes if mapped_codes is not None else nearby_codes
                metrics["mapped_csv_files"] = sum(
                    1 for _, match in codes if match and match.group("code") in available_codes
                )
                nearby_infos = [
                    (info, match.group("code"))
                    for info, match in codes
                    if match and match.group("code") in nearby_codes
                ]
                metrics["nearby_csv_files"] = len(nearby_infos)

                for info, code in nearby_infos:
                    point_scores = [
                        (index, checkpoint_scores[code])
                        for index, checkpoint_scores in enumerate(point_checkpoint_scores)
                        if code in checkpoint_scores
                    ]
                    cached_path, cache_hit = _ensure_extracted_csv(
                        daily_archive,
                        info,
                        cache_root,
                        entry_date,
                    )
                    if cache_hit:
                        metrics["cache_hits"] += 1
                    else:
                        metrics["extracted_csv_files"] += 1
                    try:
                        with cached_path.open("r", encoding="utf-8-sig", newline="") as text_stream:
                            reader = csv.reader(text_stream)
                            try:
                                header = next(reader)
                            except StopIteration:
                                metrics["scanned_csv_files"] += 1
                                continue

                            columns = {name.strip(): index for index, name in enumerate(header)}
                            required = (
                                "fusionRelevantNationality",
                                "fusionRelevantLicensePlate",
                                "enforcementPositionId",
                            )
                            if any(name not in columns for name in required):
                                raise SearchError(
                                    "invalid_csv_header",
                                    "A selected checkpoint file does not have the expected BG Toll columns.",
                                    422,
                                )

                            country_index = columns["fusionRelevantNationality"]
                            plate_index = columns["fusionRelevantLicensePlate"]
                            position_index = columns["enforcementPositionId"]
                            class_index = columns.get("measuredVehicleClass")
                            seen_file_keys: set[tuple[str, str]] = set()
                            for row in reader:
                                metrics["rows_read"] += 1
                                if max(country_index, plate_index, position_index) >= len(row):
                                    metrics["invalid_rows"] += 1
                                    continue
                                if row[position_index].strip() != code:
                                    metrics["invalid_rows"] += 1
                                    continue
                                if class_filter is not None and (
                                    class_index is None or class_index >= len(row)
                                    or row[class_index].strip() != class_filter
                                ):
                                    continue

                                country = row[country_index].strip().upper()
                                plate = row[plate_index].strip()
                                if not country or not PLATE_PATTERN.fullmatch(plate):
                                    continue
                                normalized_plate = plate.upper()
                                if normalized_plate == "0" * 16:
                                    continue

                                key = (country, normalized_plate)
                                if key in seen_file_keys:
                                    continue
                                seen_file_keys.add(key)
                                for point_index, score in point_scores:
                                    daily_best = daily_best_per_point[point_index]
                                    if score > daily_best.get(key, -1.0):
                                        daily_best[key] = score
                    except OSError as error:
                        raise SearchError(
                            "cache_unavailable",
                            "Could not read an extracted checkpoint CSV. Check the cache directory and drive access.",
                            503,
                        ) from error
                    metrics["scanned_csv_files"] += 1

    except SearchError:
        raise
    except OSError as error:
        raise SearchError(
            "archive_unavailable",
            "The selected daily archive could not be read. Check that the external drive is connected.",
            503,
        ) from error
    except (EOFError, zipfile.BadZipFile, RuntimeError, csv.Error, UnicodeError, zlib.error) as error:
        raise SearchError(
            "corrupt_archive_data",
            "A selected daily archive or CSV could not be read. Remove this date and try again.",
            422,
        ) from error

    return daily_best_per_point, metrics


def prepare_search(
    date_index: dict[date, zipfile.ZipInfo],
    conflicts: set[date],
    checkpoints: dict[str, dict[str, Any]],
    entries: list[dict[str, Any]],
) -> dict[date, dict[str, Any]]:
    date_groups: dict[date, dict[str, Any]] = {}

    for point_number, entry in enumerate(entries, start=1):
        entry_date = date.fromisoformat(entry["date"])
        daily_info = available_archive_member(entry_date, date_index, conflicts)
        if daily_info is None:
            raise SearchError(
                "date_unavailable",
                f"No daily archive is available for {entry_date.isoformat()}.",
                422,
                {"date": entry_date.isoformat()},
            )

        checkpoint_scores = entry_checkpoint_scores(entry, checkpoints, point_number)
        group = date_groups.setdefault(
            entry_date,
            {"daily_info": daily_info, "point_checkpoint_scores": []},
        )
        group["point_checkpoint_scores"].append(checkpoint_scores)

    return date_groups


def search_archive(
    archive_path: str | Path,
    cache_root: str | Path,
    date_index: dict[date, zipfile.ZipInfo],
    conflicts: set[date],
    checkpoints: dict[str, dict[str, Any]],
    entries: list[dict[str, Any]],
    *,
    vehicle_class: int | None = DEFAULT_VEHICLE_CLASS,
) -> dict[str, Any]:
    totals: dict[tuple[str, str], float] = {}
    coverage: list[dict[str, Any]] = []
    mapped_codes = set(checkpoints)
    cache_root = Path(cache_root)
    date_groups = prepare_search(date_index, conflicts, checkpoints, entries)

    try:
        with zipfile.ZipFile(archive_path, "r") as outer_archive:
            for entry_date, group in date_groups.items():
                daily_info = group["daily_info"]
                point_checkpoint_scores = group["point_checkpoint_scores"]
                try:
                    daily_best_per_point, metrics = _read_daily_best(
                        outer_archive,
                        daily_info,
                        point_checkpoint_scores,
                        cache_root,
                        entry_date,
                        mapped_codes,
                        vehicle_class=vehicle_class,
                    )
                except SearchError as error:
                    details = {**error.details, "date": entry_date.isoformat()}
                    raise SearchError(error.code, error.message, error.status, details) from error
                if not metrics["nearby_csv_files"]:
                    raise SearchError(
                        "no_checkpoint_coverage",
                        f"No selected checkpoint CSVs are available for {entry_date.isoformat()}.",
                        422,
                        {
                            "date": entry_date.isoformat(),
                            "nearby_checkpoints": len({
                                code
                                for scores in point_checkpoint_scores
                                for code in scores
                            }),
                            "total_csv_files": metrics["total_csv_files"],
                            "mapped_csv_files": metrics["mapped_csv_files"],
                        },
                    )

                observed_vehicles: set[tuple[str, str]] = set()
                for daily_best in daily_best_per_point:
                    merge_point_scores(totals, daily_best)
                    observed_vehicles.update(daily_best)
                coverage.append(
                    {
                        "date": entry_date.isoformat(),
                        "locations": len(point_checkpoint_scores),
                        "nearby_checkpoints": len({
                            code
                            for scores in point_checkpoint_scores
                            for code in scores
                        }),
                        "total_csv_files": metrics["total_csv_files"],
                        "mapped_csv_files": metrics["mapped_csv_files"],
                        "nearby_csv_files": metrics["nearby_csv_files"],
                        "scanned_csv_files": metrics["scanned_csv_files"],
                        "cache_hits": metrics["cache_hits"],
                        "extracted_csv_files": metrics["extracted_csv_files"],
                        "rows_read": metrics["rows_read"],
                        "invalid_rows": metrics["invalid_rows"],
                        "observed_vehicles": len(observed_vehicles),
                    }
                )
                del daily_best_per_point
    except SearchError:
        raise
    except (OSError, EOFError, zipfile.BadZipFile, RuntimeError) as error:
        raise SearchError(
            "archive_unavailable",
            "The historical archive could not be opened. Check that the external drive is connected.",
            503,
        ) from error

    point_count = len(entries)
    distinct_dates = len(date_groups)
    maximum_score = SEARCH_RADIUS_KM * point_count
    minimum_score = maximum_score * MINIMUM_MATCH_FRACTION
    qualifying = sorted(
        (
            (key, score)
            for key, score in totals.items()
            if score + 1e-9 >= minimum_score
        ),
        key=lambda item: (-item[1], item[0][0], item[0][1]),
    )
    candidates = len(qualifying)
    candidate_scores = [
        {
            "country": country,
            "pseudonym": pseudonym,
            "points": round(score, 2),
        }
        for (country, pseudonym), score in qualifying[:CANDIDATE_TABLE_LIMIT]
    ]
    return {
        "observed": len(totals),
        "candidates": candidates,
        "candidate_scores": candidate_scores,
        "candidate_scores_truncated": candidates > len(candidate_scores),
        "dates": distinct_dates,
        "points": point_count,
        "vehicle_class": vehicle_class,
        "minimum_score": int(minimum_score),
        "maximum_score": int(maximum_score),
        "coverage": coverage,
    }
