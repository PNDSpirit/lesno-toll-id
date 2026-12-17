"""Capture an on-demand preview of a Shtrack vehicle page."""

import os
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

from search import PLATE_PATTERN, SearchError

SHTRACK_URL = "https://traffic.shtrack.net/"
CHROME_MACOS = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
PREVIEW_RENDERER = threading.BoundedSemaphore(1)


def render_route_preview(vehicle_key: str) -> bytes:
    if not PLATE_PATTERN.fullmatch(vehicle_key):
        raise SearchError("invalid_vehicle_key", "Choose a valid vehicle key.", 400)

    chrome = os.environ.get("CHROME_PATH") or shutil.which("google-chrome") or shutil.which("chromium")
    if not chrome and CHROME_MACOS.is_file():
        chrome = str(CHROME_MACOS)
    if not chrome:
        raise SearchError("preview_unavailable", "Chrome or Chromium is needed for route previews.", 503)
    if not PREVIEW_RENDERER.acquire(blocking=False):
        raise SearchError("preview_busy", "Another route preview is loading. Try again shortly.", 503)

    try:
        with tempfile.TemporaryDirectory(prefix="passage-preview-") as directory:
            screenshot = Path(directory) / "route.png"
            subprocess.run(
                [
                    chrome, "--headless", "--disable-background-networking", "--no-first-run",
                    "--no-default-browser-check", "--hide-scrollbars", "--window-size=1120,760",
                    "--virtual-time-budget=8000", f"--user-data-dir={directory}",
                    f"--screenshot={screenshot}", f"{SHTRACK_URL}{vehicle_key.upper()}",
                ],
                check=True,
                timeout=20,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return screenshot.read_bytes()
    except (OSError, subprocess.SubprocessError) as error:
        raise SearchError("preview_unavailable", "Could not load the Shtrack route preview.", 502) from error
    finally:
        PREVIEW_RENDERER.release()
