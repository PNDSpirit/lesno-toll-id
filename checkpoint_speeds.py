"""Scan BG Toll passage speeds once and write a standalone chart and CSV."""

import argparse
import csv
import gzip
import json
import math
import os
import tempfile
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import duckdb

from archive_store import _stage_csvs, source_signature
from search import archive_date_index

ROOT = Path(__file__).resolve().parent
BIN_WIDTH = 5
MAX_SPEED = 250
MIN_RANKING_SAMPLE = 1000
CLASS_NAMES = {
    "all": "All vehicles", "1": "Passenger cars", "0": "Motorcycles",
    "2": "Cars with trailers", "3": "Trucks 3.5–12 t", "4": "Trucks, 2 axles",
    "5": "Trucks, 3 axles", "6": "Trucks, 4 axles", "7": "Trucks, 5+ axles",
    "8": "Buses up to 12 t", "9": "Heavy buses", "?": "Unknown class",
}


def scan_day(archive, member, scratch_root):
    with tempfile.TemporaryDirectory(prefix="checkpoint-speeds-", dir=scratch_root) as directory:
        _, schemas = _stage_csvs(archive, member, Path(directory))
        counts = Counter()
        with duckdb.connect(config={"threads": 2, "memory_limit": "768MB"}) as db:
            for header, paths in schemas.items():
                columns = {f"col_{index}": "VARCHAR" for index in range(len(header))}
                checkpoint = f"col_{header.index('enforcementPositionId')}"
                speed = f"col_{header.index('vehicleSpeed')}"
                vehicle_class = (
                    f"col_{header.index('measuredVehicleClass')}" if "measuredVehicleClass" in header else "NULL"
                )
                rows = db.execute(f"""
                    WITH measurements AS (
                        SELECT coalesce(trim({checkpoint}), '') AS checkpoint,
                               CASE WHEN regexp_full_match(trim({vehicle_class}), '[0-9]')
                                    THEN trim({vehicle_class}) ELSE '?' END AS class,
                               try_cast({speed} AS DOUBLE) * 3.6 AS kmh
                        FROM read_csv(?, columns = ?, header = true, auto_detect = false,
                                      delim = ',', quote = '"', escape = '"', null_padding = true,
                                      strict_mode = false, parallel = false)
                    )
                    SELECT checkpoint, class,
                           CASE WHEN kmh IS NULL OR NOT isfinite(kmh) OR kmh <= 0 THEN -1
                                WHEN kmh >= {MAX_SPEED} THEN -2
                                ELSE floor(kmh / {BIN_WIDTH})::INTEGER END AS bin,
                           count(*)
                    FROM measurements GROUP BY ALL
                """, [paths, columns]).fetchall()
                for code, category, bucket, count in rows:
                    counts[code, category, bucket] += count
    return [[*key, count] for key, count in counts.items()]


def collect(archive, dates, output, scratch_root, workers, first):
    partitions = output / "daily"
    partitions.mkdir(parents=True, exist_ok=True)

    def process(day):
        member = dates[day]
        signature = source_signature(member)
        path = partitions / f"{day}.json.gz"
        if path.exists():
            with gzip.open(path, "rt") as stream:
                cached = json.load(stream)
            if cached["source"] != signature:
                raise ValueError(f"{day}: cached counts came from a different source")
            return path
        rows = scan_day(archive, member, scratch_root)
        expected = ROOT / "Historical passages data Parquet" / str(day) / "metadata.json"
        if expected.is_file():
            manifest = json.loads(expected.read_text())
            if manifest["source"] == signature and sum(row[3] for row in rows) != manifest["passages"]:
                raise ValueError(f"{day}: speed scan row count does not match the archive import")
        temporary = path.with_suffix(".tmp")
        with gzip.open(temporary, "wt", compresslevel=3) as stream:
            json.dump({"source": signature, "rows": rows}, stream, separators=(",", ":"))
        temporary.replace(path)
        return path

    # An evenly spaced preliminary sample becomes part of the full scan.
    ordered = sorted(dates)
    sample_indexes = {round(i * (len(ordered) - 1) / max(1, first - 1)) for i in range(first)}
    sample = [day for index, day in enumerate(ordered) if index in sample_indexes]
    remaining = [day for index, day in enumerate(ordered) if index not in sample_indexes]
    paths = []
    start = time.monotonic()
    batches = [sample] + [remaining[index:index + 250] for index in range(0, len(remaining), 250)]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for batch in batches:
            if not batch:
                continue
            for path in pool.map(process, batch):
                paths.append(path)
                if len(paths) % 50 == 0 or len(paths) == len(dates):
                    print(f"{len(paths):,}/{len(dates):,} days · {time.monotonic() - start:.0f}s", flush=True)
            write_report(paths, len(dates), output)
            print(f"Chart updated: {output / 'index.html'} ({len(paths):,} days)", flush=True)


def summarize(histogram):
    speeds = [histogram[index] for index in range(MAX_SPEED // BIN_WIDTH)]
    count = sum(speeds)

    def percentile(fraction):
        target = math.ceil(count * fraction)
        cumulative = 0
        for index, observations in enumerate(speeds):
            cumulative += observations
            if cumulative >= target:
                return (index + 0.5) * BIN_WIDTH

    return {
        "n": count,
        "missing": histogram[-1],
        "high": histogram[-2],
        "p50": percentile(0.50) if count else None,
        "p85": percentile(0.85) if count else None,
        "p95": percentile(0.95) if count else None,
        "bins": speeds,
    }


def write_report(paths, total_days, output):
    histograms = defaultdict(Counter)
    for path in paths:
        with gzip.open(path, "rt") as stream:
            for code, category, bucket, count in json.load(stream)["rows"]:
                histograms[code, category][bucket] += count
                histograms[code, "all"][bucket] += count

    catalog = json.loads((ROOT / "static" / "data" / "checkpoints.json").read_text())
    stations = defaultdict(dict)
    for (code, category), histogram in histograms.items():
        if code:
            stations[code][category] = summarize(histogram)
    payload = {
        "stations": [{"code": code, "name": catalog.get(code, {}).get("name", code), "classes": categories}
                     for code, categories in sorted(stations.items())],
        "classes": CLASS_NAMES,
        "days": len(paths), "totalDays": total_days,
        "start": min(path.name[:10] for path in paths), "end": max(path.name[:10] for path in paths),
        "rows": sum(sum(histogram.values()) for (_, category), histogram in histograms.items() if category == "all"),
        "unknownCheckpoint": sum(histograms["", "all"].values()),
        "minRankingSample": MIN_RANKING_SAMPLE, "binWidth": BIN_WIDTH, "maxSpeed": MAX_SPEED,
    }
    template = (ROOT / "checkpoint_speed_chart.html").read_text()
    report = template.replace("/* REPORT DATA */", json.dumps(payload, ensure_ascii=False).replace("<", "\\u003c"))
    html_tmp = output / "index.html.tmp"
    html_tmp.write_text(report, encoding="utf-8")
    html_tmp.replace(output / "index.html")
    csv_tmp = output / "checkpoints.csv.tmp"
    with csv_tmp.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["checkpoint", "name", "vehicle_class", "valid_passages", "missing_or_nonpositive_speed",
                         "at_or_above_250_kmh", "median_kmh", "p85_kmh", "p95_kmh", "share_120_kmh_or_more",
                         "share_140_kmh_or_more"])
        for station in payload["stations"]:
            for category, row in station["classes"].items():
                bins, count = row["bins"], row["n"]
                writer.writerow([station["code"], station["name"], category, count, row["missing"], row["high"],
                                 row["p50"], row["p85"], row["p95"],
                                 sum(bins[120 // BIN_WIDTH:]) / count if count else "",
                                 sum(bins[140 // BIN_WIDTH:]) / count if count else ""])
    csv_tmp.replace(output / "checkpoints.csv")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--scratch", type=Path, default=Path(os.environ.get("TMPDIR", "/tmp")))
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=3)
    parser.add_argument("--preview-days", type=int, default=12)
    args = parser.parse_args()
    dates, conflicts = archive_date_index(args.archive)
    if not dates or conflicts:
        parser.error("archive index is empty or has conflicting dates")
    collect(args.archive, dates, args.output, args.scratch, args.workers, args.preview_days)


if __name__ == "__main__":
    main()
