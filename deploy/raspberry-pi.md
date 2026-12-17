# Passage on a Raspberry Pi

Use **64-bit Raspberry Pi OS**, ideally on a Pi with at least 4 GB of RAM. Keep the application on the Pi’s system disk and both the archive and database on the external HDD. The release includes the web app, offline map, first-run converter, and standalone speed charts. The chart snapshot is aggregate-only.

## 1. Prepare the drive

Attach or mount the existing drive on the Pi. Keep `Historical passages data.zip` unchanged. The installer takes the **mount point**, plus an optional subdirectory within that mount if the archive is nested. Both must be reachable and writable by your Pi user where conversion needs to write.

```text
/mnt/passage-data/                        # example external mount point
  Historical passages data.zip             # original; about 235 GB
  Historical passages data Parquet/        # reuse if already present, or generate here
  .passage-work/                           # conversion scratch space
```

Budget about **60 GB of additional free space** on the drive for a fresh conversion. The full database took about 46 GB on the Mac; the converter stages only one day at a time by default. Configure the drive to mount at the same path on reboot (for example with an `/etc/fstab` entry using the drive’s UUID). Check the existing filesystem with `lsblk -f`; do not format a drive containing your only copy. A native Linux filesystem such as ext4 works well, but you can also use an existing compatible writable mount.

The Mac currently reaches the source archive as a network share. On the Pi you can instead attach the physical drive, or mount that same share if you want to keep it connected to its current host. In either case the three paths above should be on that mount, not the Pi’s SD card.

## 2. Transfer and install the website

From the Mac, transfer only the release package. If rebuilding it from the project directory, run `python3 deploy/package.py`; it packages an explicit list of files.

```sh
scp passage-pi.tar.gz YOUR_PI_USER@YOUR_PI_HOST:
```

On the Pi:

```sh
sudo apt update
sudo apt install python3-venv
# Optional, to enable in-app route-preview screenshots:
sudo apt install chromium

tar -xzf ~/passage-pi.tar.gz -C ~
cd ~/passage
bash deploy/install-pi.sh /mnt/passage-data
```

For a nested archive, use `bash deploy/install-pi.sh /mnt/passage-data '2tbfolder/Mac'` with the actual subdirectory. Installation downloads Python wheels to the Pi but sends no archive or database files. It registers two services. `passage-import` validates existing converted dates and converts only missing ones; the `passage` website starts after that succeeds. The import runs under systemd and continues if you disconnect from SSH. A fresh conversion on the Pi may take hours. If you need a port other than 8000, prefix the install command with `PASSAGE_PORT=8002` (or your chosen port).

```sh
sudo journalctl -u passage-import -u passage -f
curl http://127.0.0.1:8000/health
```

If interrupted, fix the underlying issue and run `sudo systemctl start passage.service` again. The importer resumes from completed dates. If it reports an incomplete date directory, inspect it and move that specific directory aside before retrying. Keep the external HDD mounted while either service runs.

## 3. Open it from the Mac

Forward a local port over SSH; the Pi’s origin stays on loopback.

```sh
ssh -N -L 127.0.0.1:8000:127.0.0.1:8000 YOUR_PI_USER@YOUR_PI_HOST
```

Open <http://127.0.0.1:8000/>. If the Mac already serves Passage on port 8000, use the alternative port on **both** ends of the SSH forward, or test from another machine. To move `lesno-toll-id.pndspirit.app`, first verify a search on the Pi, then move the existing Cloudflare Tunnel connector using the current tunnel configuration and credentials. Keep the Pi on port 8000 for the existing tunnel origin (`http://127.0.0.1:8000`). Only one host should serve the live site during cutover; keep the Mac deployment available until the Pi is verified. Cloudflare credentials are not part of the package.
