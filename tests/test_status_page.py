import json
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import status_page as sp

PLANE = {"hex": "a1b2c3", "type": "adsb_icao", "flight": "SWA12  ", "version": 2, "alt_baro": 9000,
         "nic": 8, "nac_p": 10, "lat": 33.4, "lon": -111.9, "seen": 0.5, "seen_pos": 2.0, "rssi": -20.0}


def write(folder, now, messages, *aircraft):
    (folder / "aircraft.json").write_text(json.dumps({"now": now, "messages": messages, "aircraft": aircraft}))


@pytest.fixture
def mon(tmp_path):
    m = sp.Monitor(tmp_path)
    for i in range(20):
        write(tmp_path, 1000 + i, i * 50, PLANE)
        m.sample(1000 + i)
    return m


def test_live_rate_and_track(mon):
    s = mon.snapshot(1019)
    assert s["state"] == "live" and s["rate"] == pytest.approx(50)
    assert (s["tracks"][0]["flight"], s["tracks"][0]["state"], s["tracks"][0]["gps"]) == ("SWA12", "current", "ok")


def test_ages_keep_growing_after_the_decoder_stops(mon):
    s = mon.snapshot(1019 + 70)
    assert s["state"] == "stopped" and s["rate"] == 0
    assert s["tracks"][0]["pos_age"] == pytest.approx(72) and s["tracks"][0]["state"] == "stale"


def test_silent_antenna_is_not_a_stopped_decoder(mon, tmp_path):
    for t in range(1020, 1100):         # still writing, but nothing heard, and readsb has dropped the aircraft
        write(tmp_path, t, 19 * 50)
        mon.sample(t)
    s = mon.snapshot(1099)
    assert s["state"] == "quiet" and s["quiet"] == pytest.approx(80)
    assert s["tracks"][0]["state"] == "stale"


def test_old_aircraft_leave(mon):
    mon.sample(1019 + sp.KEEP + 1)
    assert mon.snapshot(1019 + sp.KEEP + 1)["tracks"] == []


def test_decoder_restart_does_not_give_a_negative_rate(mon, tmp_path):
    write(tmp_path, 1020, 30, PLANE)
    mon.sample(1020)
    assert mon.points[-1][1] == 30


def test_nothing_written_and_half_written_files(tmp_path):
    m = sp.Monitor(tmp_path)
    m.sample(1)
    assert m.snapshot(1)["state"] == "missing"
    (tmp_path / "aircraft.json").write_text('{"now": 1, "airc')
    m.sample(2)
    assert m.snapshot(2)["state"] == "missing"


def test_expired_position_and_gps_loss():
    lost = {k: v for k, v in PLANE.items() if k not in ("seen_pos", "lat", "lon", "nic")}
    t = sp.track({**lost, "gpsOkBefore": 900.0, "lastPosition": {"seen_pos": 90.0}}, 5)
    assert (t["pos_age"], t["state"], t["gps"]) == (95, "stale", "lost")
    assert sp.track({"hex": "abc123", "type": "mode_s"}, 0)["state"] == "none"


def test_served_only_on_this_computer(mon):
    server = sp.serve(mon, 0)
    assert server.server_address[0] == "127.0.0.1"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    assert b"Receiver status" in urllib.request.urlopen(base + "/").read()
    assert "tracks" in json.load(urllib.request.urlopen(base + "/status.json"))
    with pytest.raises(urllib.error.HTTPError):
        urllib.request.urlopen(base + "/../integrity_logger.py")
    server.shutdown()
