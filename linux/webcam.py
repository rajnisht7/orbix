"""Find and create Linux loopback cameras."""
import asyncio
import fcntl
import os
import platform
from pathlib import Path
import struct


def loopback(path):
    # VIDIOC_QUERYCAP returns the driver name and device capabilities.
    info = bytearray(104)
    with open(path, "rb", buffering=0) as device:
        fcntl.ioctl(device, 0x80685600, info)
    driver = info[:16].split(b"\0", 1)[0].replace(b" ", b"").lower()
    caps, device_caps = struct.unpack_from("=II", info, 84)
    flags = device_caps if caps & 0x80000000 else caps
    return driver.startswith(b"v4l2loopback") and bool(flags & 2)


def cameras(root=Path("/sys/class/video4linux")):
    result = {}
    for entry in sorted(root.glob("video[0-9]*")):
        if not entry.name[5:].isdigit() or not entry.resolve().is_relative_to("/sys/devices/virtual"):
            continue
        path = "/dev/" + entry.name
        try:
            if loopback(path) and os.access(path, os.W_OK):
                result[path] = (entry / "name").read_text().strip()
        except OSError:
            continue
    return result


def webcam_device(root=Path("/sys/class/video4linux"), selected=None):
    available = cameras(root)
    if selected is not None:
        if selected not in available:
            raise RuntimeError("Camera unavailable. Check permissions or close other camera producers.")
        return selected
    for path, label in available.items():
        if label.casefold() == "orbix":
            return path
    if len(available) == 1:
        return next(iter(available))
    raise RuntimeError("Select or create a virtual camera on Linux")


def install_hint():
    kernel = platform.release()
    if Path("/etc/arch-release").exists():
        command = "sudo pacman -S --needed ffmpeg v4l2loopback-dkms v4l2loopback-utils polkit"
    elif Path("/etc/debian_version").exists():
        command = "sudo apt install ffmpeg v4l2loopback-dkms v4l2loopback-utils pkexec"
    else:
        command = "Install FFmpeg, v4l2loopback, v4l2loopback-ctl and pkexec."
    return (f"Install headers matching kernel {kernel}, then run the following in a terminal.\n\n"
            f"{command}\n\nChoose Create camera after installation. If the camera is already in use, "
            "stop its current producer and choose Refresh.")


def setup_command(loaded):
    if loaded:
        return ["/usr/bin/v4l2loopback-ctl", "add", "-n", "Orbix", "-x", "1"]
    return ["/usr/sbin/modprobe" if Path("/usr/sbin/modprobe").exists() else "/usr/bin/modprobe",
            "v4l2loopback", "devices=1", "card_label=Orbix", "exclusive_caps=1"]


async def create_camera():
    command = setup_command(Path("/sys/module/v4l2loopback").exists())
    if not Path("/usr/bin/pkexec").exists() or not Path(command[0]).exists():
        raise RuntimeError("Install polkit and v4l2loopback utilities or use the setup command in the guide.")
    proc = await asyncio.create_subprocess_exec("/usr/bin/pkexec", *command,
                                                stdout=asyncio.subprocess.DEVNULL,
                                                stderr=asyncio.subprocess.DEVNULL)
    try:
        if await asyncio.wait_for(proc.wait(), 35):
            raise RuntimeError("Setup cancelled or failed. Check DKMS, kernel headers and Secure Boot.")
        for _ in range(15):
            await asyncio.sleep(.1)
            if "Orbix" in cameras().values():
                return
        raise RuntimeError("Camera not ready. Check device permissions and refresh.")
    finally:
        if proc.returncode is None:
            try:
                proc.kill()
            except (ProcessLookupError, PermissionError):
                pass
