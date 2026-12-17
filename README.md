# Passage — Local BG Toll Explorer

A website for exploring BG Toll's historical passage archive. Enter GPS coordinates and archive dates to see ranked pseudonymized vehicle IDs. Multiple location points may share a date, but searches need at least four distinct dates. The browser saves your added trip points locally. DuckDB searches the local Parquet files directly.

> **Use responsibly.** Results are pseudonymized vehicle identifiers matching user-supplied clues, not proof of identity or route. This dataset can reveal sensitive travel patterns. Keep the application local and do not use it to identify or track another person.

## Requirements

- Python 3.10 or later, with DuckDB installed from `requirements.txt`.
- A converted Parquet directory. The original ZIP is only needed when converting new data.
- A modern browser.

The map uses locally bundled Leaflet, major roads, city labels, and a simplified Bulgaria outline. It makes no external network requests at runtime; map data attribution is shown on the map.
The interface defaults to Bulgarian. The BG/EN toggle remembers the language in the browser without resetting trip points or search results.

For a portable release and first-run conversion on an external HDD, see [Deploy on Raspberry Pi](deploy/raspberry-pi.md).

## Run

```sh
./start.sh
```

The server uses `Historical passages data Parquet/` beside `app.py`. To use another converted directory:

```sh
./start.sh --store "/path/to/Historical passages data Parquet"
```

The server binds only to `127.0.0.1:8000`. Open <http://127.0.0.1:8000/>. Stop it with `Ctrl-C`.

## Convert the archive

```sh
python3.13 -m venv .venv-duckdb
.venv-duckdb/bin/python -m pip install -r requirements.txt
.venv-duckdb/bin/python archive_store.py "/path/to/Historical passages data.zip"
```

By default the importer writes `Historical passages data Parquet/` beside the ZIP. Each UTC date contains `passages.parquet` with one row per passage, including its timestamp. DuckDB searches these files directly, taking each vehicle's best detection per point. Vehicle keys use unsigned 64-bit storage and are formatted back to 16 hexadecimal digits in results. The date's manifest records the source ZIP identity, row counts, file size and checkpoint coverage. Existing partitions from the earlier importer still work; their separate `observations.parquet` files are no longer used.

The importer publishes one finished date at a time and skips completed dates when you rerun it. Use `--sample 30` to convert a representative sample first, `--workers` to control parallelism, or `--scratch` to place temporary daily ZIPs and CSVs on a fast local disk. The original ZIP is kept intact. Use `--store PATH` on both importer and server for a different destination.

`./start.sh` picks up `.venv-duckdb` automatically.

## Use

1. Click the map or enter decimal **latitude, longitude** in WGS84. Pasting `42.7197, 23.4005` into the latitude field fills both coordinates.
2. Select an archive date. Optionally select **Add a time** and set the slider to a time in Bulgaria. A timed point uses the Bulgarian calendar day; a date without a time uses the archive's UTC day.
3. Add up to 32 location points, with at least four distinct dates. Multiple points may share a date; don't repeat the exact same location, date and time.
4. Choose a **Vehicle type** (default: **1 — Passenger car**), then click **Find vehicles**.

Added trip points, including their coordinates and dates, are restored after refresh in the same browser at the same local address. **Clear** removes them from the browser. Search results are not saved.
Each browser session can run one search at a time. Different visitors can search concurrently. The server stops a search after 20 seconds per point, up to 300 seconds.

Hover or tap a candidate row, or focus its key, to preview **This vehicle’s all-time trips**. The app sends the vehicle key to `traffic.shtrack.net` and captures the route page using headless Chrome or Chromium on the machine running the server. Rank 1 is preloaded after a search; viewing a preview preloads the ranks immediately above and below it. Recent previews are held in browser memory until a new search. Set `CHROME_PATH` if the browser is installed in a nonstandard location. Click the key to open the full Shtrack page.

If a coordinate lies outside Bulgaria, the app snaps it to the nearest point on the bundled country boundary. The original GPS point remains visible and editable; the 100 km scoring radius is centered on the adjusted border point. The distance between the original point and the border does not change the vehicle score.

### Score

The vehicle type filter uses `measuredVehicleClass` on each passage before scoring. **All vehicle types** also includes passages with no recorded class.

For each location point, the base score within 100 km follows `100 × (1 − √(distance_km / 100))`: 100 at 0 km, 50 at 25 km, and 0 at 100 km. The map highlights the area around each point with a gradient that fades quickly away from the center. If a time is selected, the multiplier is 3× for the same minute, decreases linearly to 2× at one hour early or late, then decreases linearly to 1× at 12 hours. Only detections on the selected Bulgarian calendar day are considered for a timed point. Both occurrences of a repeated local minute are matched when clocks go back. Timed searches require converted passage data.

A vehicle gets only its best detection score per point. Points on the same date score independently; a missing detection contributes zero and does not remove a vehicle from the search. Country and pseudonym form the matching key.

A pseudonym qualifies at **50% of the maximum possible score for the selected points**, with at least four distinct dates required. For two timed and two untimed points, the maximum is 800, so the cutoff is 400. Results are ordered by score. If fewer than 10 qualify, the table is filled to 10 from the best remaining observed vehicles, when available. The table is capped at 5,000 rows.

The interface shows the candidate ranking, vehicle keys, and each score as a percentage of the theoretical maximum for that search, rounded down. The maximum is 100 per untimed point and 300 per timed point. Checkpoint coordinates come from the current public BG Toll feed and are a proxy for historical locations; unmapped historical checkpoints are omitted. Treat matches as candidates only.

## Data sources and attribution

- **Passage data:** BG Toll's public historical passages archive, licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The archive was inspected at 234,706,209,820 bytes. It contains daily ZIPs from 2020-01-29 through 2026-09-30; 14 dates are absent in January–early February 2020. A duplicate 2025-11-30 ZIP is stored in both the November and December folders; identical duplicates are indexed once.
- **Checkpoint catalog:** [BG Toll traffic data API](https://bgtoll.bg/index.php/traffic_passes/data), snapshot generated 2026-12-15. It contains 522 directional checkpoint codes and coordinates. The API's `scp` matches historical `enforcementPositionId` and the directional CSV filename suffix. Coordinate snapshots may not reflect historic station positions.
- **Major roads and cities:** [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), snapshot timestamp 2026-12-15 20:06 UTC. The bundled overlay includes motorways, trunk and primary roads and their major links, all 27 OSM city places, and towns tagged with at least 20,000 residents. Road geometry is simplified by up to 45 metres for display. OpenStreetMap data is available under the [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) license.
- **Country outline:** [Natural Earth 1:10m Admin 0 Countries](https://www.naturalearthdata.com/downloads/10m-cultural-vectors/10m-admin-0-countries/), version 5.1.2, pinned to commit [`f1890d9`](https://github.com/nvkelso/natural-earth-vector/tree/f1890d9f152c896d250a77557a5751a93d494776). Natural Earth data is public domain. The simplified/generalized boundary is for map interaction and approximate snapping; it is not a surveyed or legal border.
- **Map library:** [Leaflet 1.9.4](https://leafletjs.com/), locally bundled under `static/vendor/` (BSD-2-Clause; see its license file).

## API

`GET /health` checks that the web server is responding without accessing the archive.

Search with `POST /api/search` and JSON:

```json
{
  "vehicle_class": 1,
  "entries": [
    {"lat": 42.6977, "lon": 23.3219, "date": "2024-01-10", "time": "14:30"},
    {"lat": 42.5048, "lon": 27.4626, "date": "2024-01-13"},
    {"lat": 42.1354, "lon": 24.7453, "date": "2024-02-22"},
    {"lat": 43.2141, "lon": 27.9147, "date": "2024-03-25"}
  ]
}
```

Each entry is one location point. `time` is optional and uses `HH:MM` in Bulgarian local time. Entries may share a date, but the request must include at least four distinct dates, no more than 32 points, and no identical location/date/time combination twice.
The optional `vehicle_class` is an integer from `0` to `9`, defaults to `1`, and accepts `null` for all types. The response echoes the applied filter.

Responses contain aggregate counts, per-date coverage, adjusted coordinates, and each displayed vehicle’s country, pseudonymized key, and point total. `candidates` counts the vehicles that qualify at 50%; `candidate_scores` contains the displayed rows, including any below-cutoff results used to fill the top 10. The response indicates when qualifying rows are omitted by the 5,000-row cap. These pseudonyms are sensitive travel-data identifiers, not real license plates. Keep the app local and do not use results to identify or track another person.
The response field `backend` is `duckdb`. A second concurrent search in the same session returns `409 search_busy`; a timed-out search returns `504 search_timeout`. Browser sessions are identified by an anonymous, signed cookie. A reverse proxy must forward that cookie on page and search requests and pass back `Set-Cookie`. API clients without cookies are grouped by their source address. Route previews use `POST /api/route-preview` with a `vehicle_key` and return a PNG.

## Tests

```sh
python3 -m unittest discover -s tests -v
```

The tests use temporary synthetic ZIP files and the bundled country boundary; they do not modify or extract the real archive.
