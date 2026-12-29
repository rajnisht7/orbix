"""Open a separate Chromium browser instance for the extended display."""
import asyncio
import hashlib
import os
import shutil
import subprocess
import threading

import psutil

from browse import BROWSERS
from windows import kwin


def profile_name(key):
    return "orbix-phone-" + hashlib.sha256(key.encode()).hexdigest()[:20]


def installed():
    for kind in ("brave", "chromium", "chrome", "edge"):
        for command in BROWSERS[kind][0]:
            path = shutil.which(command)
            if path:
                return kind, path
    return None


def launch(executable, folder, label, allowed):
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    profile = "--user-data-dir=" + str(folder.resolve())
    args = [executable, profile, "--class=" + label, "--no-first-run", "--no-default-browser-check",
            "--new-window", "about:blank"]
    # A second invocation may hand the new window to the running phone profile.
    pids = []
    for process in psutil.process_iter(["cmdline"]):
        command = process.info["cmdline"] or []
        if profile in command and not any(arg.startswith("--type=") for arg in command):
            pids.append(process.pid)
    if not allowed():
        raise PermissionError
    env = dict(os.environ, PULSE_PROP=f"orbix.display={label} module-stream-restore.id=sink-input-by-orbix:{label}")
    proc = subprocess.Popen(args, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, start_new_session=True)
    threading.Thread(target=proc.wait, daemon=True).start()
    return [*pids, proc.pid]


async def open_window(host, key, session, output):
    def allowed():
        return (host.mirror.task is session and not host.mirror.stopping and host.mirror.extended
                and host.mirror.owner == key and host.mirror.audio_output == output
                and key in host.devices and key in host.apps)

    if not allowed():
        return "Enable Apps and keyboard for this phone on Linux."
    browser = installed()
    if not browser:
        return "Install a native Brave, Chromium, Chrome or Edge browser on Linux."
    kind, path = browser
    label = profile_name(key)
    folder = host.file.parent / "phone-browsers" / label / kind
    try:
        existing = [row[2] for row in await kwin()]
        pids = await asyncio.to_thread(launch, path, folder, label, allowed)
    except Exception:
        return "Could not start a separate browser. Check Apps access and Plasma."
    if not allowed():
        return "Display or Apps access changed."
    try:
        await kwin(placement=dict(output=output, label=label, pids=pids, existing=existing))
    except Exception:
        return "Could not confirm placement. Drag the new browser onto the phone display."
    return "Separate browser on phone display"
