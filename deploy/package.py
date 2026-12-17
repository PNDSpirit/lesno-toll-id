"""Build a portable Passage tarball with source, web assets and aggregate charts."""

import argparse
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = (
    "README.md", "deploy/raspberry-pi.md", "deploy/install-pi.sh", "deploy/package.py",
    "start.sh", "requirements.txt", "app.py", "search_runtime.py", "search.py", "indexed_search.py",
    "archive_store.py", "geography.py", "route_preview.py", "checkpoint_speeds.py",
    "checkpoint_speed_chart.html",
    "static/index.html", "static/app.js", "static/locale.js", "static/style.css",
    "static/data/bulgaria.geojson", "static/data/checkpoints.json",
    "static/data/major-cities.geojson", "static/data/major-roads.geojson",
    "static/vendor/leaflet.js", "static/vendor/leaflet.css",
    "static/vendor/leaflet-LICENSE.txt", "static/vendor/README.txt",
)
AGGREGATES = ("checkpoint-speed-report/index.html", "checkpoint-speed-report/checkpoints.csv")


def public_file(info: tarfile.TarInfo) -> tarfile.TarInfo:
    info.uid = info.gid = 0
    info.uname = info.gname = "root"
    info.mode = 0o755 if info.name.endswith("/start.sh") else 0o644
    return info


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", type=Path, default=ROOT / "passage-pi.tar.gz")
    parser.add_argument("--without-speed-report", action="store_true",
                        help="Omit the two generated aggregate reports if unavailable.")
    args = parser.parse_args()
    files = FILES if args.without_speed_report else FILES + AGGREGATES
    for name in files:
        path = ROOT / name
        if not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(ROOT):
            parser.error(f"Missing regular release file: {name}")
    try:
        with tarfile.open(args.output, "x:gz") as archive:
            for name in files:
                archive.add(ROOT / name, arcname=f"passage/{name}", recursive=False, filter=public_file)
    except FileExistsError:
        parser.error(f"{args.output} already exists. Choose a new output path.")
    print(f"{args.output} ({args.output.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
