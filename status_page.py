#!/usr/bin/env python3
"""Receiver health and track age, live in the browser.

Run inside WSL while start-adsb.ps1 is running:
    wsl python3 status_page.py        then open http://127.0.0.1:8070

Reads the JSON files readsb writes. Nothing leaves this computer, and it
works without internet.
"""
import argparse
import json
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from integrity_logger import make_row

AGING = 15          # seconds since the last position
STALE = 60
DECODER_DOWN = 10   # readsb rewrites aircraft.json about once a second
QUIET = 15          # seconds without a single message
HISTORY = 600
KEEP = 300          # readsb forgets an aircraft after about 60 seconds; show it longer
PAGE = Path(__file__).with_name("status_page.html")
SOURCES = {"adsb": "ADS-B", "adsr": "ADS-R", "tisb": "TIS-B", "mlat": "MLAT", "mode": "Mode S"}


def read_json(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def track(ac, lag):
    """One aircraft for the page. lag is how old the file itself is, so ages
    keep growing after the decoder stops."""
    pos = ac if "seen_pos" in ac else ac.get("lastPosition") or {}
    age = pos["seen_pos"] + lag if "seen_pos" in pos else None
    state = ("none" if age is None else "current" if age < AGING
             else "aging" if age < STALE else "stale")
    row = make_row(0, ac)
    gps = None if row is None else "lost" if row[11] else "weak" if row[12] else "ok" if row[8] is not None else None
    kind = str(ac.get("type", ""))
    return {
        "hex": ac["hex"], "flight": (ac.get("flight") or "").strip() or None,
        "source": SOURCES.get(kind.split("_")[0], "Other"),
        "alt": ac.get("alt_baro"), "speed": ac.get("gs"), "rssi": ac.get("rssi"),
        "seen": ac.get("seen", 0) + lag, "pos_age": age, "state": state, "gps": gps,
    }


class Monitor:
    """Keeps a short history of the message counter to work out rates."""

    def __init__(self, json_dir):
        self.dir = json_dir
        self.heard = {}             # hex: (aircraft entry, time of the file it came from)
        self.points = deque()       # (time, messages since the last point)
        self.total = self.last_message = self.last_now = None
        self.lock = threading.Lock()

    def sample(self, clock=None):
        clock = time.time() if clock is None else clock
        data = read_json(self.dir / "aircraft.json")
        with self.lock:
            if data and data.get("now") != self.last_now:
                total, self.last_now = data.get("messages", 0), data.get("now")
                new = 0 if self.total is None else total - self.total
                if new < 0:             # readsb restarted and began counting again
                    new = total
                if new > 0:
                    self.last_message = clock
                self.total = total
                self.points.append((clock, new))
                for ac in data.get("aircraft", []):
                    self.heard[ac["hex"]] = (ac, self.last_now)
            while self.points and self.points[0][0] < clock - HISTORY:
                self.points.popleft()
            self.heard = {h: (ac, t) for h, (ac, t) in self.heard.items()
                          if ac.get("seen", 0) + clock - t < KEEP}

    def rate(self, clock, seconds):
        """Messages per second, over no more time than has been watched."""
        if not self.points:
            return None
        watched = min(seconds, clock - self.points[0][0])
        if watched < 3:
            return None
        return sum(n for t, n in self.points if t > clock - watched) / watched

    def snapshot(self, clock=None):
        clock = time.time() if clock is None else clock
        data = read_json(self.dir / "aircraft.json") or {}
        stats = (read_json(self.dir / "stats.json") or {}).get("last1min", {}).get("local", {})
        lag = max(0.0, clock - data["now"]) if "now" in data else None
        with self.lock:
            tracks = [track(ac, max(0.0, clock - t)) for ac, t in self.heard.values()]
            rate = self.rate(clock, 10)
            quiet = None if self.last_message is None else clock - self.last_message
            started = self.points[0][0] if self.points else clock
            buckets = [None] * 60
            for t, n in self.points:
                i = 59 - int((clock - t) // 10)
                if 0 <= i < 60:
                    buckets[i] = (buckets[i] or 0) + n / 10
        tracks.sort(key=lambda t: (t["flight"] is None, t["flight"] or t["hex"]))
        if lag is None:
            state = "missing"
        elif lag > DECODER_DOWN:
            state = "stopped"
        elif quiet is None or quiet > QUIET:
            state = "starting" if clock - started < QUIET else "quiet"
        else:
            state = "live"
        fresh = sorted(t["rssi"] for t in tracks if t["seen"] < 30 and t["rssi"] is not None)
        return {
            "state": state, "file_age": lag, "quiet": quiet,
            "rate": 0 if state in ("stopped", "missing") else rate,
            "signal": fresh[len(fresh) // 2] if fresh and state == "live" else None,
            "noise": stats.get("noise") if state in ("live", "quiet") else None,
            "history": buckets, "tracks": tracks,
        }


def serve(monitor, port):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/":
                body, kind = PAGE.read_bytes(), "text/html; charset=utf-8"
            elif self.path == "/status.json":
                body, kind = json.dumps(monitor.snapshot()).encode(), "application/json"
            else:
                return self.send_error(404)
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main():
    p = argparse.ArgumentParser(description="Receiver health and track age for readsb.")
    p.add_argument("--json-dir", type=Path, default=Path.home() / "readsb-json")
    p.add_argument("--port", type=int, default=8070)
    args = p.parse_args()
    monitor = Monitor(args.json_dir)

    def poll():
        while True:
            monitor.sample()
            time.sleep(1)

    threading.Thread(target=poll, daemon=True).start()
    try:
        server = serve(monitor, args.port)
    except OSError:
        raise SystemExit(f"Port {args.port} is in use. Is the page already running? Otherwise add --port 8071.")
    print(f"[+] Open http://127.0.0.1:{args.port}\n[*] Ctrl+C to stop", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[+] Stopped.")


if __name__ == "__main__":
    main()
