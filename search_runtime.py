"""Run a local DuckDB search in a process that can be stopped at its deadline."""

import json
import subprocess
import sys
from datetime import date
from pathlib import Path

from geography import snap_to_geometry
from indexed_search import search_index
from search import SearchError

SECONDS_PER_POINT = 20
MAX_SEARCH_SECONDS = 300


def run_search(store, dates, checkpoints, boundary, entries, vehicle_class):
    timeout = min(SECONDS_PER_POINT * len(entries), MAX_SEARCH_SECONDS)
    request = {
        "store": str(store),
        "dates": [day.isoformat() for day in dates],
        "checkpoints": checkpoints,
        "boundary": boundary,
        "entries": entries,
        "vehicle_class": vehicle_class,
    }
    try:
        completed = subprocess.run(
            [sys.executable, "-B", __file__],
            input=json.dumps(request), text=True, capture_output=True, check=True, timeout=timeout,
        )
    except subprocess.TimeoutExpired as error:
        raise SearchError(
            "search_timeout",
            f"The search stopped after {timeout} seconds. Try fewer trip points.",
            504,
            {"seconds": timeout},
        ) from error
    response = json.loads(completed.stdout)
    if "error" in response:
        raise SearchError(**response["error"])
    return response["result"]


def _search(request):
    resolved = []
    for entry in request["entries"]:
        original = (entry["original"]["lat"], entry["original"]["lon"])
        effective, adjusted = snap_to_geometry(original, request["boundary"])
        resolved.append({
            **entry,
            "effective": {"lat": effective[0], "lon": effective[1]},
            "adjusted": adjusted,
        })
    result = search_index(
        Path(request["store"]), {date.fromisoformat(day) for day in request["dates"]},
        request["checkpoints"], resolved, vehicle_class=request["vehicle_class"],
    )
    if result is None:
        raise SearchError("index_unavailable", "A converted archive partition could not be read.", 503)
    result["entries"] = resolved
    return result


if __name__ == "__main__":
    try:
        response = {"result": _search(json.load(sys.stdin))}
    except SearchError as error:
        response = {"error": {
            "code": error.code, "message": error.message, "status": error.status, "details": error.details,
        }}
    json.dump(response, sys.stdout, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
