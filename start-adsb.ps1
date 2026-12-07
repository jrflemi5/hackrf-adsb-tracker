# start-adsb.ps1
# Run as Administrator from PowerShell.
# Attaches HackRF to WSL, starts readsb, launches Virtual Radar Server and map.

# --- Config ---
$VRS_PATH = "C:\Program Files (x86)\VirtualRadar\VirtualRadar.exe"
$MAP_URL  = "http://127.0.0.1/VirtualRadar"
$SBS_PORT = 30003

function Get-HackRFBusId {
    $list = usbipd list 2>&1
    $line = $list | Select-String "1d50:6089"
    if (-not $line) { return $null }
    return ($line.Line.Trim() -split '\s+')[0]
}

# --- Detect HackRF ---
Write-Host "[*] Scanning for HackRF One..."
$busid = Get-HackRFBusId
if (-not $busid) {
    Write-Error "HackRF One not detected. Make sure it's plugged in and try again."
    exit 1
}
Write-Host "[+] Found HackRF at busid $busid"

# --- Detach HackRF (don't touch WSL itself) ---
Write-Host "[*] Detaching HackRF..."
usbipd detach --busid $busid 2>&1 | Out-Null
Start-Sleep -Seconds 2

# --- Ensure WSL is running ---
Write-Host "[*] Ensuring WSL is running..."
$wslRunning = wsl -e bash -c "echo ok" 2>&1
if ($wslRunning -ne "ok") {
    Write-Host "[*] Starting WSL..."
    Start-Process wsl -ArgumentList "-e", "bash", "-c", "sleep 20" -WindowStyle Minimized
    Start-Sleep -Seconds 6
}

# --- Write launcher script ---
Write-Host "[*] Writing launcher script..."
wsl -e bash -c "printf '#!/bin/bash\ncd ~/readsb\n./readsb --device-type hackrf --net --net-sbs-port $SBS_PORT --quiet\necho\necho --- readsb exited ---\nbash' > /home/reagan/launch-readsb.sh && chmod +x /home/reagan/launch-readsb.sh"

# --- Attach HackRF ---
$busid = Get-HackRFBusId
Write-Host "[*] Attaching HackRF at busid $busid to WSL..."
usbipd bind --busid $busid 2>&1 | Out-Null
Start-Sleep -Seconds 1
$attach = usbipd attach --wsl --busid $busid 2>&1
if ($LASTEXITCODE -ne 0) {
    Write-Error "Failed to attach HackRF to WSL. Output: $attach"
    exit 1
}
Write-Host "[+] HackRF attached to WSL"
Start-Sleep -Seconds 2

# --- Launch readsb ---
Write-Host "[*] Starting readsb in WSL..."
Start-Process "cmd.exe" -ArgumentList "/k wsl bash /home/reagan/launch-readsb.sh" -WindowStyle Normal
Start-Sleep -Seconds 5

# --- Launch Virtual Radar Server ---
Write-Host "[*] Launching Virtual Radar Server..."
Start-Process $VRS_PATH
Start-Sleep -Seconds 4

# --- Open map ---
Write-Host "[*] Opening map..."
Start-Process $MAP_URL

Write-Host ""
Write-Host "[+] Stack is up. Map: $MAP_URL"
Write-Host "[+] To stop: close the readsb window and exit VRS."
