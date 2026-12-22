"""Manage saved Wi-Fi networks and paired Bluetooth devices."""
import os
import re
import subprocess
import shutil
import time


def run(*args):
    try:
        result = subprocess.run(args, env={**os.environ, "LC_ALL": "C"}, timeout=28,
                                stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                errors="replace")
    except FileNotFoundError:
        raise ValueError(f"Install {args[0]} on Linux.") from None
    except subprocess.TimeoutExpired:
        raise ValueError(f"{args[0]} timed out. Check the laptop.") from None
    if result.returncode:
        raise ValueError((result.stderr or result.stdout).strip()[:140] or f"{args[0]} failed")
    return result.stdout.strip()


def wifi():
    enabled = run("nmcli", "radio", "wifi") == "enabled"
    lines = run("nmcli", "-t", "-e", "no", "-f", "UUID,TYPE,ACTIVE,NAME", "connection", "show")
    rows = []
    for line in lines.splitlines():
        fields = line.split(":", 3)
        if len(fields) == 4 and fields[1] in ("wifi", "802-11-wireless"):
            uid, _, active, name = fields
            if re.fullmatch(r"[a-fA-F0-9-]{36}", uid):
                rows.append([uid, name, active == "yes"])
    return enabled, rows


def bluetooth():
    info = run("bluetoothctl", "show")
    if "Powered:" not in info:
        raise ValueError("No Bluetooth controller available.")
    connected = {line.split()[1] for line in run("bluetoothctl", "devices", "Connected").splitlines()
                 if line.startswith("Device ") and len(line.split()) >= 2}
    rows = []
    for line in run("bluetoothctl", "devices", "Paired").splitlines():
        match = re.fullmatch(r"Device ((?:[\da-fA-F]{2}:){5}[\da-fA-F]{2}) (.+)", line)
        if match:
            address, name = match.groups()
            rows.append([address, name, address in connected])
    return bool(re.search(r"Powered:\s+yes", info)), rows


def select(rows, value):
    matches = [uid for uid, name, _ in rows if uid == value]
    if not matches:
        matches = [uid for uid, name, _ in rows if name.casefold() == value.casefold()]
    if len(matches) != 1:
        raise ValueError("No unique match. Select a saved network or paired device in Connections.")
    return matches[0]


def activate(uid):
    if not shutil.which("gdbus"):
        run("nmcli", "-w", "22", "connection", "up", "uuid", uid)
        return
    destination = "org.freedesktop.NetworkManager"
    path = "/org/freedesktop/NetworkManager"
    call = ("gdbus", "call", "--system", "--dest", destination, "--object-path")
    profile = run(*call, path + "/Settings", "--method", destination + ".Settings.GetConnectionByUuid", uid)
    found = re.search(r"'(/org/freedesktop/NetworkManager/Settings/[a-zA-Z0-9_]+)'", profile)
    if not found:
        raise ValueError("Saved network is no longer available")
    run(*call, path, "--method", destination + ".ActivateConnection", found[1], "/", "/")


def change(action, value):
    network = action.startswith("wifi")
    status = wifi if network else bluetooth
    state, rows = status()
    if action.endswith(("_on", "_off")):
        wanted = action.endswith("_on")
        if state != wanted:
            mode = "on" if wanted else "off"
            if network:
                run("nmcli", "radio", "wifi", mode)
            else:
                run("bluetoothctl", "power", mode)
            if status()[0] != wanted:
                raise ValueError("Radio did not change. Check the laptop's hardware switch.")
        return "Enabled" if wanted else "Disabled"
    if not state:
        raise ValueError("Turn the radio on first.")
    uid = select(rows, value)
    if network:
        activate(uid)
    else:
        run("bluetoothctl", "connect", uid)
    deadline = time.monotonic() + (22 if network else 5)
    while True:
        if any(key == uid and active for key, _, active in status()[1]):
            return "Connected"
        if time.monotonic() >= deadline:
            raise ValueError("Connection could not be verified. Check range and laptop permissions.")
        time.sleep(.5)
