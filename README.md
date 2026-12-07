# HackRF ADS-B Aircraft Tracker

A one-command ADS-B receiver that turns a **HackRF One** on a Windows PC into a live map of nearby aircraft. It uses Windows for the map and WSL2 for decoding.

Every session, `start-adsb.ps1` hands the HackRF over to WSL2, starts the [readsb](https://github.com/wiedehopf/readsb) decoder on 1090 MHz, and feeds the decoded messages to [Virtual Radar Server](https://www.virtualradarserver.co.uk/), which draws the map in your browser.

## How it works

```
 HackRF One ──USB──► usbipd-win ──► WSL2 (Ubuntu)
  1090 MHz                           readsb --device-type hackrf
                                       │  Mode S / ADS-B decode
                                       ▼
                               SBS BaseStation feed (TCP :30003)
                                       │   (WSL mirrored networking)
                                       ▼
                         Virtual Radar Server (Windows)
                                       │
                                       ▼
                     http://127.0.0.1/VirtualRadar  — live map
```

- **RF front end:** HackRF One (1 MHz–6 GHz, 8-bit ADC, half-duplex) tuned to 1090 MHz.
- **USB passthrough:** [usbipd-win](https://github.com/dorssel/usbipd-win) attaches the HackRF (`1d50:6089`) to WSL2. The script detaches and re-attaches it on every run so a stale attachment can't break the session.
- **Decoder:** readsb, built with HackRF support (`make RTLSDR=no HACKRF=yes`), puts out SBS-format messages on port 30003.
- **Display:** Virtual Radar Server reads the SBS feed and serves the map.

## Requirements

- Windows 10/11 with WSL2 (Ubuntu)
- HackRF One and a 1090 MHz-capable antenna
- [usbipd-win](https://github.com/dorssel/usbipd-win)
- [Virtual Radar Server](https://www.virtualradarserver.co.uk/) installed at `C:\Program Files (x86)\VirtualRadar\`
- WSL set to mirrored networking, so Windows can reach readsb's port. Put this in `%USERPROFILE%\.wslconfig`, then run `wsl --shutdown`:
  ```ini
  [wsl2]
  networkingMode=mirrored
  ```

## Setup (one time)

In WSL:

```bash
bash setup-readsb.sh
```

This installs the build dependencies, clones readsb into `~/readsb`, and builds it with HackRF support.

> **Note:** `start-adsb.ps1` writes its launcher to `/home/reagan/`. Before you run it, change that path to your own WSL home directory.

In Virtual Radar Server, add a receiver: **Format** = BaseStation, **Address** = `127.0.0.1`, **Port** = `30003`.

## Usage

1. Plug in the HackRF.
2. Open PowerShell **as Administrator** and run:
   ```powershell
   .\start-adsb.ps1
   ```
3. The map opens at `http://127.0.0.1/VirtualRadar`.

To stop, close the readsb window and exit Virtual Radar Server.

## Troubleshooting

| Problem | Fix |
|---|---|
| Script won't run (execution policy) | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` |
| HackRF not detected | Check `usbipd list` for `1d50:6089` and make sure it was plugged in before you ran the script |
| readsb says "HackRF not found" | Re-attach with `usbipd detach --busid <id>` then `usbipd attach --wsl --busid <id>`, and check with `hackrf_info` in WSL |
| `usbipd attach` blocked | Allow inbound TCP 3240 in Windows Firewall, including the Hyper-V firewall rule for WSL |
| Map is empty or won't load | In VRS, check that Feed Status shows *Connected*. The URL is `http://127.0.0.1/VirtualRadar` |
| readsb missing | In WSL: `cd ~/readsb && make RTLSDR=no HACKRF=yes` |

## Roadmap

- Kalman-filter track smoothing on the decoded positions
- Use the same receive pipeline for a GPS jamming/spoofing detector
