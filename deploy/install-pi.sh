#!/usr/bin/env bash
set -euo pipefail

usage() {
    echo "Usage: bash deploy/install-pi.sh MOUNT_POINT [DATA_SUBDIRECTORY]" >&2
    echo "The mounted data directory must contain Historical passages data.zip." >&2
    exit 2
}

fail() {
    printf '%s\n' "$*" >&2
    exit 1
}

[[ $# -ge 1 && $# -le 2 ]] || usage
[[ $(uname -s) == Linux && $(uname -m) == aarch64 ]] ||
    fail "Use 64-bit Raspberry Pi OS (Linux aarch64)."
[[ $EUID -ne 0 ]] || fail "Run as your regular Pi user; the installer uses sudo for systemd."
command -v systemctl >/dev/null || fail "systemd is required."

root=$(realpath -- "$(dirname -- "$0")/..")
mount=$(realpath -e -- "$1")
mountpoint -q -- "$mount" || fail "Mount the external drive at $mount before installing."
[[ $mount != / ]] || fail "Select the external drive's mount point, not the root filesystem."

data=$(realpath -e -- "$mount/${2:-.}")
[[ $data == "$mount" || $data == "$mount/"* ]] || fail "The data directory must be on the mounted drive."
archive=$(realpath -e -- "$data/Historical passages data.zip")
store=$(realpath -m -- "$data/Historical passages data Parquet")
work=$(realpath -m -- "$data/.passage-work")
for path in "$archive" "$store" "$work"; do
    [[ $path == "$mount/"* ]] || fail "Data paths must stay on the mounted drive: $path"
done
[[ -f $archive && -r $archive ]] || fail "Cannot read the archive: $archive"
[[ -d $data && -w $data ]] || fail "The Pi user needs write access to $data."
# These are inserted verbatim into quoted unit arguments. Spaces are supported.
for path in "$root" "$mount" "$archive" "$store" "$work"; do
    case $path in
        *['"\$%']*|*$'\n'*|*$'\r'*) fail "Unsupported character in path: $path" ;;
    esac
done
workers=${PASSAGE_IMPORT_WORKERS:-1}
[[ $workers =~ ^[1-6]$ ]] || fail "PASSAGE_IMPORT_WORKERS must be 1 through 6."
port=${PASSAGE_PORT:-8000}
[[ $port =~ ^[1-9][0-9]{0,4}$ && $port -ge 1024 && $port -le 65535 ]] ||
    fail "PASSAGE_PORT must be 1024 through 65535."

sudo -v
umask 077
mkdir -p -- "$work"
python3 -m venv "$root/.venv-duckdb"
"$root/.venv-duckdb/bin/python" -m pip install --only-binary=:all: -r "$root/requirements.txt"

unit_dir=$(mktemp -d)
trap 'rm -f -- "$unit_dir/passage-import.service" "$unit_dir/passage.service"; rmdir -- "$unit_dir"' EXIT
user_id=$(id -u)
mountpoint_cmd=$(command -v mountpoint)
cat > "$unit_dir/passage-import.service" <<EOF
[Unit]
Description=Prepare the Passage database on the external drive
RequiresMountsFor="$mount"

[Service]
Type=oneshot
RemainAfterExit=yes
TimeoutStartSec=infinity
User=$user_id
UMask=0077
WorkingDirectory="$work"
Environment=PYTHONUNBUFFERED=1
ExecStartPre=$mountpoint_cmd -q -- "$mount"
ExecStart="$root/.venv-duckdb/bin/python" "$root/archive_store.py" "$archive" --store "$store" --scratch "$work" --workers $workers
EOF
cat > "$unit_dir/passage.service" <<EOF
[Unit]
Description=Passage BG Toll Explorer
Requires=passage-import.service
After=passage-import.service
RequiresMountsFor="$mount"

[Service]
Type=simple
User=$user_id
UMask=0077
WorkingDirectory="$work"
Environment=PYTHONUNBUFFERED=1
ExecStartPre=$mountpoint_cmd -q -- "$mount"
ExecStart="$root/start.sh" --port $port --store "$store"
Restart=on-failure
RestartSec=5s

[Install]
WantedBy=multi-user.target
EOF
sudo install -m 0644 "$unit_dir/passage-import.service" "$unit_dir/passage.service" /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now --no-block passage.service
echo "Passage will listen on 127.0.0.1:$port when the database is ready."
echo "Follow progress: journalctl -u passage-import -u passage -f"
