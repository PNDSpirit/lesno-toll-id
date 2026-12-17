"""Score the same trip points against the converted archive partitions."""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from archive_store import PASSAGES, partition_path, read_partition
from search import (
    CANDIDATE_TABLE_LIMIT,
    MINIMUM_MATCH_FRACTION,
    SEARCH_RADIUS_KM,
    SearchError,
    entry_checkpoint_scores,
)

SOFIA = ZoneInfo("Europe/Sofia")
MAX_TIME_MULTIPLIER = 3
MINIMUM_RESULTS_SHOWN = 10


def bulgarian_time_window(day: date, clock: str) -> tuple[datetime, datetime, datetime, datetime]:
    """Return a local calendar day's bounds and the possible selected minute(s), as naive UTC."""
    local_minute = datetime.combine(day, time.fromisoformat(clock))
    try:
        day_start = datetime.combine(day, time.min, tzinfo=SOFIA).astimezone(timezone.utc)
        day_end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=SOFIA).astimezone(timezone.utc)
        minutes = [local_minute.replace(tzinfo=SOFIA, fold=fold).astimezone(timezone.utc) for fold in (0, 1)]
    except OverflowError as error:
        raise SearchError("invalid_date", "Choose a date in the Bulgarian passage archive.", 400) from error
    valid_minutes = [
        minute.replace(tzinfo=None) for minute in minutes
        if minute.astimezone(SOFIA).replace(tzinfo=None) == local_minute
    ]
    if not valid_minutes:
        raise SearchError(
            "invalid_time", f"{clock} does not occur in Bulgaria on {day} because the clocks change.", 400,
            {"date": day.isoformat(), "time": clock},
        )
    return day_start.replace(tzinfo=None), day_end.replace(tzinfo=None), valid_minutes[0], valid_minutes[-1]


def search_index(
    store: Path,
    available_dates: set[date],
    checkpoints: dict[str, dict[str, Any]],
    entries: list[dict[str, Any]],
    *,
    vehicle_class: int | None,
) -> dict[str, Any] | None:
    """Return None if the selected dates are not all converted yet."""
    import duckdb

    metadata = {}
    date_sources: dict[date, dict[date, set[str]]] = {}
    point_rows = []
    locations = Counter()
    timed_points = 0
    try:
        for point, entry in enumerate(entries):
            day = date.fromisoformat(entry["date"])
            clock = entry.get("time")
            window = (None, None, None, None)
            archive_days = (day,)
            if clock is not None:
                timed_points += 1
                window = bulgarian_time_window(day, clock)
                archive_days = (window[0].date(), (window[1] - timedelta(minutes=1)).date())
            sources = [archive_day for archive_day in dict.fromkeys(archive_days) if archive_day in available_dates]
            if not sources:
                raise SearchError(
                    "date_unavailable", f"No daily archive is available for {day}.", 422,
                    {"date": day.isoformat()},
                )
            scores = entry_checkpoint_scores(entry, checkpoints, point + 1)
            locations[day] += 1
            for archive_day in sources:
                if archive_day not in metadata:
                    partition = read_partition(store, archive_day)
                    if partition is None:
                        return None
                    metadata[archive_day] = partition
                date_sources.setdefault(day, {}).setdefault(archive_day, set()).update(scores)
                point_rows.extend(
                    (point, day, archive_day, code, score, *window) for code, score in scores.items()
                )
    except (OSError, ValueError, KeyError) as error:
        raise SearchError("index_unavailable", "A converted archive partition could not be read.", 503) from error

    coverage = []
    for day, sources in date_sources.items():
        nearby_codes = set().union(*sources.values())
        total_files = mapped_files = 0
        nearby_files = []
        for archive_day, codes in sources.items():
            files = metadata[archive_day]["files"]
            total_files += sum(file[0] for file in files.values())
            mapped_files += sum(files[code][0] for code in checkpoints.keys() & files.keys())
            nearby_files.extend(files[code] for code in codes & files.keys())
        if not nearby_files:
            raise SearchError(
                "no_checkpoint_coverage", f"No selected checkpoint CSVs are available for {day}.", 422,
                {"date": day.isoformat(), "nearby_checkpoints": len(nearby_codes),
                 "total_csv_files": total_files, "mapped_csv_files": mapped_files},
            )
        coverage.append({
            "date": day.isoformat(), "locations": locations[day], "nearby_checkpoints": len(nearby_codes),
            "total_csv_files": total_files, "mapped_csv_files": mapped_files,
            "nearby_csv_files": sum(file[0] for file in nearby_files),
            "scanned_csv_files": 0, "cache_hits": 0, "extracted_csv_files": 0,
            "rows_read": sum(file[1] for file in nearby_files),
            "invalid_rows": sum(file[2] for file in nearby_files),
        })

    paths = [str(partition_path(store, day) / PASSAGES) for day in metadata]
    maximum_score = SEARCH_RADIUS_KM * (len(entries) + (MAX_TIME_MULTIPLIER - 1) * timed_points)
    minimum_score = maximum_score * MINIMUM_MATCH_FRACTION
    try:
        with duckdb.connect(config={"threads": 2, "memory_limit": "768MB"}) as db:
            db.execute("""
                CREATE TABLE scores AS
                SELECT unnest(?::INTEGER[]) AS point, unnest(?::DATE[]) AS search_date,
                       unnest(?::DATE[]) AS archive_date, unnest(?::VARCHAR[]) AS checkpoint,
                       unnest(?::DOUBLE[]) AS score, unnest(?::TIMESTAMP[]) AS day_start,
                       unnest(?::TIMESTAMP[]) AS day_end, unnest(?::TIMESTAMP[]) AS target,
                       unnest(?::TIMESTAMP[]) AS alternate_target
            """, [list(column) for column in zip(*point_rows)])
            class_clause = "" if vehicle_class is None else "AND vehicle_class = ?"
            score_expression = "score"
            time_clause = ""
            if timed_points:
                # The bonus falls by one in the first hour, then by one over the next eleven.
                minute_offset = """least(
                        abs(date_diff('minute', target, timestamp_utc)),
                        abs(date_diff('minute', alternate_target, timestamp_utc))
                    )"""
                score_expression = f"""
                    CASE WHEN target IS NULL THEN score ELSE score * (
                        {MAX_TIME_MULTIPLIER} - least(1.0, {minute_offset} / 60.0)
                        - least(1.0, greatest(0.0, {minute_offset} - 60) / 660.0)
                    ) END
                """
                time_clause = "AND (target IS NULL OR (timestamp_utc >= day_start AND timestamp_utc < day_end))"
            args = [paths] if vehicle_class is None else [paths, vehicle_class]
            db.execute(f"""
                CREATE TABLE best AS
                SELECT search_date, point, country, vehicle_id, max({score_expression}) AS score
                FROM read_parquet(?) AS passages
                JOIN scores ON passages.archive_date = scores.archive_date
                           AND passages.source_checkpoint = scores.checkpoint
                WHERE passages.checkpoint = passages.source_checkpoint
                  AND country IS NOT NULL AND vehicle_id IS NOT NULL
                  AND passages.source_checkpoint IN (SELECT checkpoint FROM scores) {class_clause} {time_clause}
                GROUP BY search_date, point, country, vehicle_id
            """, args)
            per_day = dict(db.execute("""
                SELECT search_date, count(DISTINCT (country, vehicle_id))
                FROM best GROUP BY search_date
            """).fetchall())
            db.execute("""
                CREATE TABLE totals AS
                SELECT country, vehicle_id, sum(score ORDER BY point) AS score
                FROM best GROUP BY country, vehicle_id
            """)
            observed, candidates = db.execute("""
                SELECT count(*), count(*) FILTER (WHERE score + 1e-9 >= ?) FROM totals
            """, [minimum_score]).fetchone()
            display_limit = min(max(candidates, MINIMUM_RESULTS_SHOWN), CANDIDATE_TABLE_LIMIT)
            rows = db.execute("""
                SELECT country, vehicle_id, score FROM totals
                ORDER BY score DESC, country, vehicle_id LIMIT ?
            """, [display_limit]).fetchall()
    except duckdb.Error as error:
        raise SearchError("index_unavailable", "Could not query the converted archive.", 503) from error

    for day, item in zip(date_sources, coverage):
        item["observed_vehicles"] = per_day.get(day, 0)
    return {
        "backend": "duckdb",
        "observed": observed,
        "candidates": candidates,
        "candidate_scores": [
            {"country": country, "pseudonym": f"{vehicle_id:016X}", "points": round(score, 2)}
            for country, vehicle_id, score in rows
        ],
        "candidate_scores_truncated": candidates > len(rows),
        "dates": len(date_sources),
        "points": len(entries),
        "vehicle_class": vehicle_class,
        "minimum_score": int(minimum_score),
        "maximum_score": int(maximum_score),
        "coverage": coverage,
    }
