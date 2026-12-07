#!/bin/bash
# setup-readsb.sh
# Run this ONCE inside WSL to build readsb with HackRF support.

set -e

echo "[*] Installing dependencies..."
sudo apt update -qq
sudo apt install -y build-essential libusb-1.0-0-dev libhackrf-dev \
    pkg-config libzstd-dev libncurses-dev git

echo "[*] Cloning readsb..."
cd ~
if [ ! -d "readsb" ]; then
    git clone https://github.com/wiedehopf/readsb.git
else
    echo "[*] readsb directory already exists, skipping clone."
fi

cd readsb

echo "[*] Building with HackRF support..."
make clean
make RTLSDR=no HACKRF=yes

echo ""
echo "[+] Done. readsb is built at ~/readsb/readsb"
echo "[+] Now run start-adsb.ps1 from Windows PowerShell (Admin) to launch the full stack."
