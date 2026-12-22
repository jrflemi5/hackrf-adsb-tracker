#!/usr/bin/env python3
"""Log ADS-B GPS integrity scores (NIC / NACp) from readsb to SQLite.

Run inside WSL while start-adsb.ps1 is running:
    python3 integrity_logger.py            log until Ctrl+C
    python3 integrity_logger.py --summary  show what has been logged

An aircraft counts as degraded when it is airborne and either
  - its NIC or NACp is below the US minimum (14 CFR 91.227: NIC 7, NACp 8), or
  - readsb reports that it lost GPS (the "gpsOkBefore" field).
readsb drops "nic" when a position expires, so low numbers alone would miss
aircraft that lost GPS completely.
"""
import argparse
import json
import sqlite3
import time
from datetime import datetime
from pathlib import Path

MIN_NIC = 7
MIN_NACP = 8
STALE_SECONDS = 30

SCHEMA = """
CREATE TABLE IF NOT EXISTS samples (
    ts REAL NOT NULL, hex TEXT NOT NULL, flight TEXT,
    lat REAL, lon REAL, alt_ft INTEGER, on_ground INTEGER NOT NULL,
    version INTEGER, nic INTEGER, nac_p INTEGER, sil INTEGER,
    gps_lost INTEGER NOT NULL, degraded INTEGER NOT NULL,
    PRIMARY KEY (ts, hex)
);
"""


def make_row(now, ac):
    """Turn one readsb aircraft entry into a table row, or None to skip it."""
    # Only direct ADS-B: MLAT, TIS-B and plain Mode S carry no scores of their own.
    if not str(ac.get("type", "")).startswith("adsb_icao"):
        return None
    alt = ac.get("alt_baro")
    ground = alt == "ground"
    version = ac.get("version")
    nic, nac_p = ac.get("nic"), ac.get("nac_p")
    lost = "gpsOkBefore" in ac
    # Version 0 transponders don't send NACp, so don't judge their numbers.
    low = (version or 0) >= 1 and (
        (nic is not None and nic < MIN_NIC)
        or (nac_p is not None and nac_p < MIN_NACP)
    )
    degraded = not ground and (low or lost)
    return (now, ac["hex"], (ac.get("flight") or "").strip() or None,
            ac.get("lat"), ac.get("lon"),
            alt if isinstance(alt, (int, float)) else None, int(ground),
            version, nic, nac_p, ac.get("sil"), int(lost), int(degraded))


def log(args):
    args.db.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(args.db))
    db.executescript(SCHEMA)
    source = args.json_dir / "aircraft.json"
    print(f"[*] Reading {source}\n[*] Writing {args.db}\n[*] Ctrl+C to stop")
    last_now, warned, flagged, alerting = None, False, set(), False
    try:
        while True:
            try:
                data = json.loads(source.read_text())
                now = float(data["now"])
            except (OSError, ValueError, KeyError):
                data, now = None, None
            if now is None or time.time() - now > STALE_SECONDS:
                if not warned:
                    print("[!] No fresh data from readsb. Is start-adsb.ps1 running?")
                    warned = True
            elif now != last_now:
                warned, last_now = False, now
                rows = [r for r in (make_row(now, a) for a in data["aircraft"]) if r]
                marks = ",".join("?" * 13)
                with db:
                    db.executemany(f"INSERT OR IGNORE INTO samples VALUES ({marks})", rows)
                bad = {r[1]: r for r in rows if r[12]}
                clock = datetime.fromtimestamp(now).strftime("%H:%M:%S")
                for hexid in sorted(set(bad) - flagged):
                    r = bad[hexid]
                    print(f"{clock} [!] {r[2] or hexid}: NIC={r[8]} NACp={r[9]}"
                          f"{' GPS LOST' if r[11] else ''}")
                flagged = set(bad)
                if len(bad) >= args.cluster and not alerting:
                    print(f"{clock} [!!] {len(bad)} aircraft degraded at once: "
                          "possible GPS interference")
                alerting = len(bad) >= args.cluster
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print("\n[+] Stopped.")
    finally:
        db.close()


def summary(args):
    if not args.db.exists():
        raise SystemExit(f"No log yet at {args.db}")
    db = sqlite3.connect(str(args.db))
    db.executescript(SCHEMA)
    n, planes, first, last = db.execute(
        "SELECT COUNT(*), COUNT(DISTINCT hex), MIN(ts), MAX(ts) FROM samples").fetchone()
    if not n:
        raise SystemExit("The log is empty.")
    print(f"{n} samples from {planes} aircraft, "
          f"{datetime.fromtimestamp(first):%Y-%m-%d %H:%M} to "
          f"{datetime.fromtimestamp(last):%Y-%m-%d %H:%M}")
    for col in ("nic", "nac_p"):
        print(f"\n{col} (airborne)")
        for value, count in db.execute(
                f"SELECT {col}, COUNT(*) FROM samples WHERE on_ground = 0 "
                f"GROUP BY {col} ORDER BY {col}"):
            print(f"  {'none' if value is None else value:>4}  {count}")
    print("\nMost degraded aircraft (near 100% often means faulty equipment)")
    rows = db.execute(
        "SELECT hex, MAX(flight), SUM(degraded), COUNT(*) FROM samples "
        "WHERE on_ground = 0 GROUP BY hex HAVING SUM(degraded) > 0 "
        "ORDER BY SUM(degraded) DESC LIMIT 10").fetchall()
    for hexid, flight, bad, total in rows:
        print(f"  {hexid}  {flight or '-':<8}  {bad}/{total} ({100 * bad / total:.0f}%)")
    if not rows:
        print("  none")


def main():
    home = Path.home()
    p = argparse.ArgumentParser(description="Log ADS-B GPS integrity scores from readsb.")
    p.add_argument("--json-dir", type=Path, default=home / "readsb-json")
    p.add_argument("--db", type=Path, default=home / "adsb-integrity" / "integrity.db")
    p.add_argument("--interval", type=float, default=5, help="seconds between samples")
    p.add_argument("--cluster", type=int, default=3,
                   help="degraded aircraft at once that trigger an alert")
    p.add_argument("--summary", action="store_true")
    args = p.parse_args()
    (summary if args.summary else log)(args)


if __name__ == "__main__":
    main()
