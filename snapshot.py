#!/usr/bin/env python3
"""ITRAC daily forecast witness.

Fetches the published forecast file (outdxlt.csv) from itrac.com, archives a dated copy,
appends SHA-256 hashes to ledger.csv, asks the Wayback Machine to snapshot
each URL, and stamps each archived file with OpenTimestamps (Bitcoin-anchored).
Run once each weekday evening after the 4:45 PM ET publish.
"""
import csv, hashlib, os, subprocess, sys, time, urllib.request
from datetime import datetime, timezone

URLS = [
    "https://itrac.com/outdxlt.csv",
]
LEDGER = "ledger.csv"
ARCHIVE = "archive"
UA = {"User-Agent": "itrac-ledger/1.0"}


def fetch(url, tries=3):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                return r.read()
        except Exception as e:
            print(f"fetch {url} failed ({e}), attempt {i + 1}", file=sys.stderr)
            time.sleep(10)
    sys.exit(f"could not fetch {url}")


def last_row(csv_bytes):
    lines = [l for l in csv_bytes.decode("ascii", "replace").splitlines() if l.strip()]
    return lines[-1].split(",")


def previous_hash(name):
    if not os.path.exists(LEDGER):
        return None
    h = None
    with open(LEDGER, newline="") as f:
        for row in csv.DictReader(f):
            if row["file"] == name:
                h = row["sha256"]
    return h


def wayback(url):
    try:
        req = urllib.request.Request("https://web.archive.org/save/" + url, headers=UA)
        with urllib.request.urlopen(req, timeout=120) as r:
            print(f"wayback {url}: HTTP {r.status}")
    except Exception as e:
        print(f"wayback {url} failed ({e}); continuing", file=sys.stderr)


def ots(*args):
    try:
        subprocess.run(["ots", *args], check=False)
    except FileNotFoundError:
        print("ots client not installed; skipping OpenTimestamps", file=sys.stderr)


def main():
    fetched = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    data = {u: fetch(u) for u in URLS}

    row = last_row(data[URLS[0]])
    data_date = row[0]
    close = row[1] if len(row) > 1 else ""
    forecast = row[2] if len(row) > 2 else ""

    changed = [u for u in URLS
               if hashlib.sha256(data[u]).hexdigest() != previous_hash(u.rsplit("/", 1)[1])]
    if not changed:
        print("No change since last snapshot; nothing to record.")
        upgrade()
        return

    day_dir = os.path.join(ARCHIVE, data_date)
    os.makedirs(day_dir, exist_ok=True)
    new_ledger = not os.path.exists(LEDGER)
    with open(LEDGER, "a", newline="") as f:
        w = csv.writer(f)
        if new_ledger:
            w.writerow(["fetched_utc", "data_date", "gspc_close", "forecast", "file", "sha256"])
        for u in URLS:
            name = u.rsplit("/", 1)[1]
            path = os.path.join(day_dir, name)
            with open(path, "wb") as out:
                out.write(data[u])
            w.writerow([fetched, data_date, close, forecast, name,
                        hashlib.sha256(data[u]).hexdigest()])
            ots("stamp", path)

    for u in URLS:
        wayback(u)
    upgrade()
    print(f"Recorded {data_date}: close {close}, forecast {forecast!r}")


def upgrade():
    pending = pending_ots()
    if pending:
        ots("upgrade", *pending)


def pending_ots():
    out = []
    for root, _, files in os.walk(ARCHIVE):
        out += [os.path.join(root, f) for f in files if f.endswith(".ots")]
    return out


if __name__ == "__main__":
    main()
