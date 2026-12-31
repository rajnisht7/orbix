#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ $EUID == 0 ]]; then
    echo "Start Orbix as your desktop user." >&2
    exit 1
fi
if [[ ! -x .venv/bin/python ]]; then
    python3 -m venv .venv
fi
if ! .venv/bin/python -c 'import aiohttp, dbus_next, psutil, cryptography, qrcode, evdev, PIL.ImageTk' 2>/dev/null; then
    .venv/bin/python -m pip install -r requirements.txt
fi
if [[ ! -w /dev/uinput ]]; then
    echo "Touchpad and keyboard need write access to /dev/uinput. See README.md." >&2
fi
if [[ -n ${WAYLAND_DISPLAY:-} ]]; then
    if ! command -v wl-paste >/dev/null || ! command -v wl-copy >/dev/null; then
        echo "Clipboard sharing needs wl-clipboard." >&2
    fi
elif ! command -v xclip >/dev/null; then
    echo "Clipboard sharing needs xclip." >&2
fi
exec .venv/bin/python linux/orbix.py "$@"
