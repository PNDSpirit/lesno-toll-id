"""Convert the BG Toll ZIP into daily Parquet partitions, using DuckDB."""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import shutil
import tempfile
import time
import zipfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

from search import CSV_CODE_PATTERN, archive_date_index

STORE_VERSION = 1
PASSAGES = "passages.parquet"
SOURCE_FIELDS = (
    "enforcementPositionId", "detectionTimestampUtc", "fusionRelevantNationality",
    "fusionRelevantLicensePlate", "measuredVehicleClass",
)


def default_store(archive_path: Path) -> Path:
    return archive_path.with_name(archive_path.stem + " Parquet")


def partition_path(store: Path, day: date) -> Path:
    return store / day.isoformat()


def source_signature(source: zipfile.ZipInfo) -> dict:
    return {"name": source.filename, "size": source.file_size, "crc": source.CRC}


def read_partition(store: Path, day: date, source: zipfile.ZipInfo | None = None) -> dict | None:
    partition = partition_path(store, day)
    try:
        with (partition / "metadata.json").open() as manifest:
            metadata = json.load(manifest)
    except FileNotFoundError:
        return None
    if metadata["version"] != STORE_VERSION or (source is not None and metadata["source"] != source_signature(source)):
        raise ValueError(f"{day}: Parquet partition belongs to a different archive or format")
    if (partition / PASSAGES).stat().st_size != metadata["bytes"][PASSAGES]:
        raise ValueError(f"{day}: incomplete Parquet file {PASSAGES}")
    return metadata


def _stage_csvs(archive_path: Path, source: zipfile.ZipInfo, scratch: Path) -> tuple[list, dict]:
    # Read the stored daily ZIP sequentially from the network disk, then seek locally.
    daily_path = scratch / "day.zip"
    with zipfile.ZipFile(archive_path) as outer, outer.open(source) as incoming, daily_path.open("wb") as target:
        shutil.copyfileobj(incoming, target, 4 * 1024 * 1024)
    sources = []
    schemas = defaultdict(list)
    with zipfile.ZipFile(daily_path) as daily:
        for member in daily.infolist():
            if member.is_dir() or not member.filename.lower().endswith(".csv"):
                continue
            match = CSV_CODE_PATTERN.search(Path(member.filename).name)
            code = match.group("code") if match else None
            path = scratch / f"{len(sources)}.csv"
            sources.append((str(path), code))
            if not member.file_size:
                continue
            with daily.open(member) as incoming, path.open("wb") as target:
                shutil.copyfileobj(incoming, target, 1024 * 1024)
            with path.open(encoding="utf-8-sig", newline="") as stream:
                header = tuple(column.strip() for column in next(csv.reader(stream), []))
            if header:
                schemas[header].append(str(path))
    return sources, schemas


def _build_partition(db, day: date, sources: list, schemas: dict, staging: Path) -> dict:
    db.execute("CREATE TABLE sources (filename VARCHAR, source_checkpoint VARCHAR)")
    if sources:
        db.executemany("INSERT INTO sources VALUES (?, ?)", sources)
    db.execute("""
        CREATE TABLE passage (
            filename VARCHAR, checkpoint VARCHAR, timestamp_text VARCHAR,
            country VARCHAR, vehicle_key VARCHAR, vehicle_class_text VARCHAR
        )
    """)
    for header, paths in schemas.items():
        # Header positions vary across years. Use generated column names rather than
        # interpolating archive-supplied headers into SQL.
        columns = {f"col_{index}": "VARCHAR" for index in range(len(header))}
        fields = [f"col_{header.index(name)}" if name in header else "NULL" for name in SOURCE_FIELDS]
        db.execute(f"""
            INSERT INTO passage
            SELECT filename, {", ".join(fields)}
            FROM read_csv(?, columns = ?, header = true, auto_detect = false,
                          delim = ',', quote = '"', escape = '"', null_padding = true,
                          strict_mode = false, filename = true)
        """, [paths, columns])

    db.execute("""
        CREATE TABLE normalized AS
        SELECT filename, source_checkpoint, trim(checkpoint) AS checkpoint,
            coalesce(try_strptime(trim(timestamp_text), '%m/%d/%Y %H:%M:%S'),
                     try_cast(trim(timestamp_text) AS TIMESTAMP)) AS timestamp_utc,
            timestamp_text, nullif(upper(trim(country)), '') AS country,
            CASE WHEN regexp_full_match(trim(vehicle_key), '[0-9A-Fa-f]{16}')
                 THEN nullif(try_cast('0x' || trim(vehicle_key) AS UBIGINT), 0) END AS vehicle_id,
            CASE WHEN regexp_full_match(trim(vehicle_class_text), '[0-9]')
                 THEN trim(vehicle_class_text)::UTINYINT END AS vehicle_class
        FROM passage JOIN sources USING (filename)
    """)
    db.execute("DROP TABLE passage")
    coverage = db.execute("""
        SELECT source_checkpoint, count(*), sum(rows_read), sum(invalid_rows)
        FROM sources LEFT JOIN (
            SELECT filename, count(*) AS rows_read,
                   count(*) FILTER (WHERE checkpoint IS DISTINCT FROM source_checkpoint
                                     OR checkpoint IS NULL) AS invalid_rows
            FROM normalized GROUP BY filename
        ) USING (filename)
        GROUP BY source_checkpoint
        ORDER BY source_checkpoint
    """).fetchall()
    passage_path = staging / PASSAGES
    db.execute("SET VARIABLE output_path = ?", [str(passage_path)])
    passage_count = db.execute("""
        COPY (
            SELECT ?::DATE AS archive_date, timestamp_utc, country, vehicle_id, vehicle_class,
                   checkpoint, source_checkpoint,
                   CASE WHEN timestamp_utc IS NULL THEN timestamp_text END AS unparsed_timestamp
            FROM normalized
            ORDER BY source_checkpoint, timestamp_utc
        ) TO (getvariable('output_path')) (FORMAT PARQUET, COMPRESSION ZSTD, ROW_GROUP_SIZE 32768)
    """, [day]).fetchone()[0]
    if passage_count != sum(row[2] or 0 for row in coverage):
        raise ValueError(f"{day}: converted row counts do not match")
    return {
        "passages": passage_count,
        "files": {code or "": [count, rows or 0, invalid or 0] for code, count, rows, invalid in coverage},
        "bytes": {PASSAGES: passage_path.stat().st_size},
    }


def convert_day(archive_path: Path, store: Path, day: date, source: zipfile.ZipInfo,
                *, scratch_root: Path | None = None) -> tuple[dict, bool]:
    import duckdb

    if (metadata := read_partition(store, day, source)) is not None:
        return metadata, False
    target = partition_path(store, day)
    if target.exists():
        raise ValueError(f"{day}: existing partition has no manifest; move it aside before retrying")
    store.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="passage-import-", dir=scratch_root) as work:
        scratch = Path(work)
        sources, schemas = _stage_csvs(archive_path, source, scratch)
        with tempfile.TemporaryDirectory(prefix=f".{day}-", dir=store) as temporary:
            staging = Path(temporary) / "ready"
            staging.mkdir(mode=0o700)
            with duckdb.connect(config={"threads": 2, "memory_limit": "1GB",
                                        "temp_directory": str(scratch / "duckdb")}) as db:
                metadata = _build_partition(db, day, sources, schemas, staging)
            metadata.update(version=STORE_VERSION, source=source_signature(source))
            (staging / "metadata.json").write_text(json.dumps(metadata, separators=(",", ":")) + "\n")
            for path in staging.iterdir():
                path.chmod(0o600)
            staging.rename(target)
    return metadata, True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--store", type=Path, help="Output directory (default: beside the archive).")
    parser.add_argument("--scratch", type=Path, help="Local scratch directory for one daily ZIP per worker.")
    parser.add_argument("--workers", type=int, default=3, choices=range(1, 7))
    parser.add_argument("--sample", type=int, metavar="DAYS", help="Convert only this many evenly spaced dates.")
    parser.add_argument("--date", type=date.fromisoformat, action="append", default=[],
                        help="Also convert this UTC date (repeatable). With --sample, adds benchmark dates.")
    args = parser.parse_args()
    archive_path = args.archive.resolve()
    store = (args.store or default_store(archive_path)).resolve()
    index, conflicts = archive_date_index(archive_path)
    if conflicts:
        parser.error(f"Conflicting archive members for: {', '.join(map(str, sorted(conflicts)))}")
    days = sorted(index)
    if not days:
        parser.error("No daily ZIPs in the archive")
    if args.sample is not None:
        if not 2 <= args.sample <= len(days):
            parser.error("--sample must be between 2 and the number of archive dates")
        days = [days[round(i * (len(days) - 1) / (args.sample - 1))] for i in range(args.sample)]
    elif args.date:
        days = []
    days = sorted(set(days).union(args.date))
    if set(days).difference(index):
        parser.error("At least one requested date is missing from the archive")

    def convert(day):
        try:
            return convert_day(archive_path, store, day, index[day], scratch_root=args.scratch)
        except Exception as error:
            return error

    print(f"Converting {len(days):,} dates to {store} using {args.workers} workers.", flush=True)
    start = time.monotonic()
    failures = converted = total_passages = total_bytes = 0
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        for count, (day, result) in enumerate(zip(days, executor.map(convert, days)), start=1):
            if isinstance(result, Exception):
                failures += 1
                print(f"{day}: FAILED: {result}", flush=True)
                continue
            metadata, added = result
            converted += added
            total_passages += metadata["passages"]
            total_bytes += metadata["bytes"][PASSAGES]
            if count % 10 == 0 or count == len(days):
                elapsed = time.monotonic() - start
                remaining = elapsed * (len(days) - count) / count
                print(f"{count:,}/{len(days):,} dates · {converted:,} new · {failures} failed · "
                      f"{total_bytes / 1e9:.2f} GB of passages · elapsed {elapsed:.0f}s · ETA {remaining / 60:.0f} min",
                      flush=True)
    print(f"{total_passages:,} passages · {failures} failed", flush=True)
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
