"""Desktop login and single-instance handling."""
import fcntl
import os
from pathlib import Path
import sys
import tempfile


class Session:
    def __init__(self, folder):
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.lock = (folder / "instance.lock").open("a")
        self.request = folder / "show-window"

    def acquire(self, background):
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if not background:
                self.request.touch(mode=0o600)
            self.lock.close()
            return False
        self.request.unlink(missing_ok=True)
        return True

    def show_requested(self):
        try:
            self.request.unlink()
        except FileNotFoundError:
            return False
        return True

    def close(self):
        self.lock.close()


def startup_path():
    config = os.environ.get("XDG_CONFIG_HOME")
    base = Path(config) if config and os.path.isabs(config) else Path.home() / ".config"
    return base / "autostart/orbix.desktop"


def startup_mode():
    try:
        data = startup_path().read_text()
    except FileNotFoundError:
        return "Off"
    except (OSError, UnicodeError):
        return "External"
    if "X-Orbix-Startup=true" not in data.splitlines():
        return "External"
    if "Hidden=true" in data.splitlines():
        return "Off"
    return "Background" if "X-Orbix-Background=true" in data.splitlines() else "Launch app"


def quote(value):
    if any(ch in value for ch in "\r\n\0"):
        raise ValueError("Unsupported path")
    value = value.replace("%", "%%")
    text = "".join(("\\" if ch in '\\"$`' else "") + ch for ch in value)
    return '"' + text.replace("\\", "\\\\") + '"'


def set_startup(mode, ip=None, port=47832):
    path = startup_path()
    if startup_mode() == "External":
        raise ValueError(f"An existing startup entry is managed outside Orbix. Check {path}")
    if mode == "Off":
        path.unlink(missing_ok=True)
        return
    if mode not in ("Background", "Launch app"):
        raise ValueError("Unknown startup mode")
    script = Path(__file__).with_name("orbix.py").absolute()
    if script == Path("/usr/share/orbix/orbix.py"):
        command = "/usr/bin/orbix"
    else:
        command = quote(sys.executable) + " -E -s -B " + quote(str(script))
    if ip:
        command += " --ip " + quote(ip)
    if port:
        command += f" --port {int(port)}"
    if mode == "Background":
        command += " --background"
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as tmp:
        tmp.write("[Desktop Entry]\nType=Application\nName=Orbix\nTerminal=false\n"
                  f"Exec={command}\nX-Orbix-Startup=true\n"
                  f"X-Orbix-Background={str(mode == 'Background').lower()}\n")
    try:
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)
