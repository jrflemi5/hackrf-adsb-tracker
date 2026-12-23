# HackRF ADS-B Aircraft Tracker

A one-command ADS-B receiver that turns a **HackRF One** on a Windows PC into a live map of nearby aircraft. It uses Windows for the map and WSL2 for decoding.

Every session, `start-adsb.ps1` hands the HackRF over to WSL2, starts the [readsb](https://github.com/wiedehopf/readsb) decoder on 1090 MHz, and feeds the decoded messages to [Virtual Radar Server](https://www.virtualradarserver.co.uk/) (VRS), which draws the map in your browser.

An optional logger, `integrity_logger.py`, records how much each aircraft trusts its own GPS position, as a first step toward detecting GPS interference.

![Virtual Radar Server map of the Phoenix area showing live aircraft decoded from a HackRF One](docs/images/map.png)

*Live aircraft over the Phoenix area, received with the HackRF One. An Ameriflight EMB-120 is selected.*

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
- **USB passthrough:** [usbipd-win](https://github.com/dorssel/usbipd-win) shares the HackRF (USB ID `1d50:6089`) with WSL2. The script detaches and re-attaches it on every run so a stale attachment from an earlier session can't break this one.
- **Decoder:** readsb, built with HackRF support (`make RTLSDR=no HACKRF=yes`), puts out SBS-format messages on TCP port 30003.
- **Display:** VRS reads the SBS feed and serves the map.
- **Integrity logging:** the SBS feed doesn't carry GPS quality scores, so readsb also writes JSON to `~/readsb-json` in WSL. `integrity_logger.py` samples it every 5 seconds into SQLite.

## Requirements

| Component | Notes |
|---|---|
| Windows 10/11 | A recent build with WSL2 support |
| WSL2 + Ubuntu | `wsl --install -d Ubuntu` |
| HackRF One | Plus a 1090 MHz-capable antenna. The stock telescoping antenna works at short range; a tuned 1090 MHz antenna works much better |
| [usbipd-win](https://github.com/dorssel/usbipd-win) | `winget install --exact dorssel.usbipd-win`, then **reboot** |
| [Virtual Radar Server](https://www.virtualradarserver.co.uk/) | The script expects `C:\Program Files (x86)\VirtualRadar\VirtualRadar.exe`. Edit `$VRS_PATH` at the top of the script if yours is elsewhere |
| Administrator rights | `usbipd bind` and `usbipd attach` need an elevated PowerShell |

## One-time setup

### 1. Turn on WSL mirrored networking

Windows needs to reach readsb's port inside WSL. Create or edit `%USERPROFILE%\.wslconfig`:

```ini
[wsl2]
networkingMode=mirrored
```

Apply it from PowerShell:

```powershell
wsl --shutdown
```

### 2. Build readsb inside WSL

Copy `setup-readsb.sh` into WSL, or run it from the Windows path under `/mnt/c/...`:

```bash
bash setup-readsb.sh
```

This installs the build dependencies, clones readsb into `~/readsb`, and builds it with HackRF support. Afterwards, check that it built:

```bash
ls -l ~/readsb/readsb
```

### 3. Check that WSL can see the HackRF (recommended)

In an **Admin** PowerShell window:

```powershell
usbipd list                          # find the BUSID for 1d50:6089
usbipd bind --busid <BUSID>          # share it (one time)
usbipd attach --wsl --busid <BUSID>
```

Then in WSL:

```bash
sudo apt install -y hackrf
hackrf_info                          # should print the board ID and serial number
```

### 4. Point Virtual Radar Server at readsb

Open VRS → **Tools → Options → Receivers**, then add a receiver:

- **Format:** BaseStation
- **Connection type:** Network
- **Address:** `127.0.0.1`
- **Port:** `30003`

Save, then check that the main VRS window shows the feed as **Connected** while readsb is running.

## Usage

1. Plug in the HackRF.
2. Open PowerShell **as Administrator**: right-click PowerShell, then **Run as administrator**.
3. Run:
   ```powershell
   cd "<path to this repo>"
   .\start-adsb.ps1
   ```
4. The map opens at `http://127.0.0.1/VirtualRadar`. Give it a minute or two to fill in.

To stop, close the readsb window and exit VRS.

### Log GPS integrity scores

Aircraft broadcast how much they trust their own GPS position (NIC and NACp). `integrity_logger.py` records those scores so drops can be spotted. With the tracker running, open a second PowerShell window (no admin needed):

```powershell
cd "<path to this repo>"
wsl python3 integrity_logger.py
```

Press Ctrl+C to stop. To see what has been logged:

```powershell
wsl python3 integrity_logger.py --summary
```

Example from a four-minute run in the Phoenix area, with healthy GPS and nothing flagged:

```
260 samples from 9 aircraft, 2026-12-21 20:35 to 2026-12-21 20:39

nic (airborne)
  none  28
     8  232

nac_p (airborne)
  none  19
     8  13
    10  228

Most degraded aircraft (near 100% often means faulty equipment)
  none
```

`none` in the score lists means readsb had no current value for that aircraft.

An airborne aircraft is flagged when NIC is below 7, NACp is below 8, or readsb reports that it lost GPS. Three or more flagged at once triggers a possible-interference alert (change this with `--cluster`). The alert has been tested with simulated aircraft only, not real interference. One flagged aircraft usually just has faulty equipment. The log is stored in WSL at `~/adsb-integrity/integrity.db`, outside this repo.

### Check receiver health and track age

A map can look fine while its data is old. `status_page.py` shows whether the receiver is hearing anything and how old each aircraft's last position is. With the tracker running, open a second PowerShell window (no admin needed):

```powershell
cd "<path to this repo>"
wsl python3 status_page.py
```

Then open `http://127.0.0.1:8070`. It tells apart a decoder that has stopped and one that is running but hearing nothing, such as with a disconnected antenna. Position ages keep counting in both cases. It is served only on this computer. Press Ctrl+C to stop.

### What the script does

1. Checks that it's running as Administrator, that usbipd and VRS are installed, and that the HackRF is plugged in.
2. Detaches the HackRF from WSL, in case a previous session left it attached.
3. Makes sure WSL is running and that readsb is built.
4. Writes `~/launch-readsb.sh` in WSL, which also creates `~/readsb-json` for the logger.
5. Shares (binds) the HackRF if it isn't already, then attaches it to WSL.
6. Starts readsb in its own window, launches VRS, and opens the map.

## Troubleshooting

Problems are grouped by the stage where they show up.

### Script won't start

| Symptom | Cause | Fix |
|---|---|---|
| `running scripts is disabled on this system` | PowerShell execution policy | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` |
| `The script ... cannot be run because it contains a "#requires" statement for running as Administrator` | PowerShell isn't elevated | Reopen it with **Run as administrator**. An elevated window usually opens in `C:\Windows\system32`, not your user folder |
| `usbipd not found` | usbipd-win isn't installed, or the terminal was opened before you installed it | Install it with winget, **reboot**, and open a new terminal |
| `Virtual Radar Server not found` | VRS isn't installed, or it's in a different folder | Install VRS, or edit `$VRS_PATH` |
| `readsb not found at ~/readsb/readsb` | readsb hasn't been built in your default WSL distro | Run `setup-readsb.sh` inside WSL. If you have several distros, check that the build is in the **default** one (`wsl -l -v`) |

### HackRF / USB passthrough

| Symptom | Cause | Fix |
|---|---|---|
| `HackRF One not detected` | The device isn't plugged in, the cable is bad, or Windows has no driver for it | Run `usbipd list` and look for `1d50:6089`. Try a different cable or port; some cables only carry power. Plug in **before** running the script |
| `The VBoxUsbMon driver is not correctly installed` | usbipd-win's USB filter driver is missing. It's VirtualBox's driver, bundled inside usbipd-win, so you **don't** need VirtualBox itself. Installing, updating or uninstalling VirtualBox can break it, and so can some Windows updates | Check with `sc.exe query VBoxUsbMon`. If it says `FAILED 1060` (service doesn't exist): `winget uninstall dorssel.usbipd-win`, **reboot**, `winget install --exact dorssel.usbipd-win`, **reboot**. It should then show `STATE: 4 RUNNING` |
| `The VBoxUsbMon driver is currently not running` | The driver is installed but hasn't loaded yet | Reboot |
| `Device is not shared; run 'usbipd bind'` | The device was never shared, or sharing was reset (a usbipd reinstall does this) | The script now binds automatically. To do it by hand: `usbipd bind --busid <BUSID>` in an **Admin** window |
| `usbipd bind` says the device is in use | A Windows program, such as SDR++ or SDR#, has the HackRF open | Close the other SDR software. As a last resort, `usbipd bind --busid <BUSID> --force`, then unplug and replug |
| `usbipd attach` hangs or times out | The Windows Firewall is blocking usbipd's port 3240 | As Admin: `New-NetFirewallRule -DisplayName "usbipd" -Direction Inbound -Protocol TCP -LocalPort 3240 -Action Allow`. With mirrored networking you may also need the Hyper-V firewall rule: `New-NetFirewallHyperVRule -Name "usbipd" -DisplayName "usbipd" -Direction Inbound -VMCreatorId '{40E0AC32-46A5-438A-A0B2-2B479E8F2E90}' -Protocol TCP -LocalPorts 3240 -Action Allow` |
| `Networking mode 'none' is not supported` | WSL started without a network, usually because mirrored mode failed to start | Run `wsl --shutdown`, wait 10 seconds, then check that `wsl -e wslinfo --networking-mode` prints `mirrored`. If it still prints `none`, check `.wslconfig`, disconnect any VPN, or reboot |
| Attach succeeds, but readsb says `HackRF not found` | The attachment dropped, or WSL lost the device | Detach and re-attach: `usbipd detach --busid <BUSID>`, then `usbipd attach --wsl --busid <BUSID>`. Check with `hackrf_info` in WSL |
| Windows SDR software can't see the HackRF | It's still attached to WSL | `usbipd detach --busid <BUSID>`, or unplug and replug it |

### readsb

| Symptom | Cause | Fix |
|---|---|---|
| The readsb window closes right away or prints `--- readsb exited ---` | Read the error above that line. Usually the HackRF isn't visible to WSL | See the USB section. Test with `hackrf_info` in WSL |
| `unknown device type hackrf` | readsb was built without HackRF support | `cd ~/readsb && make clean && make RTLSDR=no HACKRF=yes` |
| Build fails in `setup-readsb.sh` | Missing packages, or the apt package lists are out of date | `sudo apt update` and run it again. Check that `libhackrf-dev` and `libusb-1.0-0-dev` installed |
| readsb runs, but no aircraft appear anywhere | No RF signal is getting through | Check the antenna is on the **ANTENNA** port, and that you're near a window or outside. ADS-B needs line of sight, and buildings cut range a lot. To check readsb's output directly, run `nc localhost 30003` in WSL; you should see lines starting with `MSG,` |

### Virtual Radar Server and the map

| Symptom | Cause | Fix |
|---|---|---|
| VRS feed stays **Disconnected** | Windows can't reach port 30003 in WSL | Check that `.wslconfig` has `networkingMode=mirrored` and that you ran `wsl --shutdown`. Check the VRS receiver is BaseStation on `127.0.0.1:30003` |
| Map page doesn't load | Wrong URL, or VRS isn't running | Use `http://127.0.0.1/VirtualRadar`, not `localhost:8080`. Make sure the VRS window is open |
| Map loads but is empty while `nc` shows `MSG,` lines | VRS isn't connected to the feed, or it's set to the wrong format | Check the receiver settings in step 4. Restart VRS |
| Aircraft appear but have no position | Some aircraft send Mode S without ADS-B position reports, or the signal is weak | Normal for some traffic. Better antenna placement helps |

### Integrity logger

| Symptom | Cause | Fix |
|---|---|---|
| `No fresh data from readsb` | The tracker isn't running, or readsb was started without JSON output | Close the readsb window and run `start-adsb.ps1` again |
| It prints nothing after `Ctrl+C to stop` | No aircraft has weak scores | Normal. Use `--summary` to confirm that samples are being saved |

### Still stuck?

Run these and look at the output:

```powershell
usbipd --version
usbipd list
sc.exe query VBoxUsbMon
wsl -l -v
```

```bash
hackrf_info
ls -l ~/readsb/readsb
```

## Roadmap

- Map logged NIC/NACp drops by area and tune the GPS interference alert against a local baseline
- Kalman-filter track smoothing on the decoded positions
