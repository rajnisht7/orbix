import os
import shlex
import subprocess
import time
from pathlib import Path

ERRORS = (OSError, ValueError, IndexError, subprocess.SubprocessError)


class Backlight:
    def __init__(self, run, root=Path("/sys/class/backlight")):
        self.run = run
        self.root = root
        self.override = os.getenv("DESKPILOT_BACKLIGHT")
        self.backend = None
        self.plasma = "KDE" in os.getenv("XDG_CURRENT_DESKTOP", "").upper() or bool(os.getenv("KDE_FULL_SESSION"))

    def kde(self, method, *args):
        return self.run("busctl", "--user", "call", "org.kde.Solid.PowerManagement",
                        "/org/kde/Solid/PowerManagement/Actions/BrightnessControl",
                        "org.kde.Solid.PowerManagement.Actions.BrightnessControl",
                        method, *args)

    def display(self):
        service = "org.kde.ScreenBrightness"
        root = "/org/kde/ScreenBrightness"
        interface = service + ".Display"

        def get(path, prop):
            return self.run("busctl", "--user", "get-property", service, path, interface, prop).split()[-1]

        names = self.run("busctl", "--user", "get-property", service, root, service, "DisplaysDBusNames")
        for name in shlex.split(names)[2:]:
            path = root + "/" + name
            if get(path, "IsInternal") != "true":
                continue
            maximum = int(get(path, "MaxBrightness"))
            if maximum > 0:
                def set_level(value):
                    self.run("busctl", "--user", "call", service, path, interface,
                             "SetBrightness", "iu", str(value), "0")
                return maximum, lambda: int(get(path, "Brightness")), set_level
        raise OSError("No internal Plasma display")

    def desktop(self):
        if not self.plasma or self.override:
            return None
        try:
            return self.display()
        except ERRORS:
            try:
                maximum = int(self.kde("brightnessMax").split()[-1])
                if maximum > 0:
                    return (maximum, lambda: int(self.kde("brightness").split()[-1]),
                            lambda level: self.kde("setBrightness", "i", str(level)))
            except ERRORS:
                pass
        return None

    def devices(self):
        if self.override:
            return [p for p in self.root.glob("*") if p.name == self.override]

        def priority(path):
            try:
                kind = (path / "type").read_text().strip()
            except OSError:
                kind = ""
            return (not path.name.startswith(("intel_backlight", "amdgpu_bl")),
                    kind != "raw", path.name)

        return sorted(self.root.glob("*"), key=priority)

    def panel(self):
        for device in self.devices():
            try:
                maximum = int((device / "max_brightness").read_text())
                current = int((device / "brightness").read_text())
                if 0 <= current <= maximum and maximum > 0:
                    return device, maximum, current
            except ERRORS:
                continue
        if self.override:
            raise OSError("Selected backlight is unavailable")
        return None

    def read(self):
        desktop = self.desktop()
        if desktop:
            maximum, get, _ = desktop
            self.backend = "PowerDevil"
            return round(100 * get() / maximum)
        panel = self.panel()
        if panel:
            device, maximum, current = panel
            self.backend = device.name
            return round(100 * current / maximum)
        try:
            maximum = int(self.kde("brightnessMax").split()[-1])
            current = int(self.kde("brightness").split()[-1])
            if maximum > 0:
                self.backend = "KDE"
                return round(100 * current / maximum)
        except ERRORS:
            pass
        data = self.run("brightnessctl", "-c", "backlight", "-m", "info")
        self.backend = "brightnessctl"
        return int(data.split(",")[3].strip().rstrip("%"))

    def write_panel(self, device, target):
        level = device / "brightness"
        attempts = [
            ("brightnessctl", "-c", "backlight", "-d", device.name, "set", str(target)),
            ("busctl", "--system", "call", "org.freedesktop.login1",
             "/org/freedesktop/login1/session/auto", "org.freedesktop.login1.Session",
             "SetBrightness", "ssu", "backlight", device.name, str(target)),
        ]
        for command in attempts:
            try:
                self.run(*command)
                for _ in range(4):
                    if int(level.read_text()) == target:
                        return True
                    time.sleep(0.025)
            except ERRORS:
                continue
        try:
            level.write_text(str(target))
            return int(level.read_text()) == target
        except ERRORS:
            return False

    def set(self, percent):
        percent = max(1, percent)
        desktop = self.desktop()
        if desktop:
            maximum, get, write = desktop
            target = max(1, round(maximum * percent / 100))
            write(target)
            for _ in range(10):
                if abs(get() - target) <= maximum * 0.005:
                    return
                time.sleep(0.05)
            raise OSError("Plasma did not acknowledge brightness")
        panel = self.panel()
        if panel:
            device, maximum, current = panel
            target = max(1, round(maximum * percent / 100))
            if current == target or self.write_panel(device, target):
                return
            if self.override:
                raise OSError("Cannot change selected backlight")
        try:
            maximum = int(self.kde("brightnessMax").split()[-1])
            if maximum > 0:
                self.kde("setBrightness", "i", str(max(1, round(maximum * percent / 100))))
                for _ in range(6):
                    time.sleep(0.05)
                    if abs(self.read() - percent) <= 2:
                        return
        except ERRORS:
            pass
        if not panel:
            self.run("brightnessctl", "-c", "backlight", "set", f"{percent}%")
            if abs(self.read() - percent) <= 2:
                return
        raise OSError("Brightness did not change")
