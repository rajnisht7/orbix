import subprocess

from backlight import Backlight

POWER = {
    "shutdown": ("systemctl", "--no-ask-password", "poweroff"),
    "restart": ("systemctl", "--no-ask-password", "reboot"),
    "suspend": ("systemctl", "--no-ask-password", "suspend"),
    "lock": ("loginctl", "lock-session", "auto"),
}


def run(*args):
    return subprocess.check_output(args, text=True, timeout=2, stderr=subprocess.PIPE).strip()


class Controls:
    def __init__(self):
        self.mouse = None
        self.light = Backlight(lambda *args: run(*args))

    def state(self):
        state = {"type": "state"}
        try:
            volume = run("wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@")
            state.update(volume=round(float(volume.split()[1]) * 100), muted="[MUTED]" in volume)
        except (OSError, subprocess.SubprocessError, IndexError, ValueError):
            pass
        try:
            state["brightness"] = self.light.read()
        except (OSError, subprocess.SubprocessError, IndexError, ValueError):
            pass
        return state

    def apply(self, msg):
        action = msg.get("type")
        if action in ("volume", "brightness"):
            value = msg.get("value")
            if type(value) is not int or not 0 <= value <= 100:
                raise ValueError("Invalid percentage")
            if action == "volume":
                run("wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{value}%")
            else:
                self.light.set(value)
        elif action == "set_mute":
            if type(msg.get("value")) is not bool:
                raise ValueError("Invalid mute state")
            run("wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "1" if msg["value"] else "0")
        elif action == "mute":
            run("wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "toggle")
        elif action in ("move", "scroll", "left", "right"):
            x, y = msg.get("x", 0), msg.get("y", 0)
            if any(type(i) is not int or abs(i) > 2048 for i in (x, y)):
                raise ValueError("Invalid motion")
            self.pointer(action, x, y)
            return None
        elif action in POWER:
            if msg.get("confirmed") is not True:
                raise ValueError("Confirmation required")
            try:
                run(*POWER[action])
            except (OSError, subprocess.SubprocessError):
                if action != "lock":
                    raise
                run("busctl", "--user", "call", "org.freedesktop.ScreenSaver",
                    "/ScreenSaver", "org.freedesktop.ScreenSaver", "Lock")
            return {"type": "accepted", "action": action}
        elif action != "state":
            raise ValueError("Unknown command")
        return self.state()

    def open_mouse(self):
        from evdev import UInput, ecodes as e
        from evdev.uinput import UInputError

        if self.mouse is None:
            try:
                self.mouse = UInput({
                    e.EV_KEY: [e.BTN_LEFT, e.BTN_RIGHT],
                    e.EV_REL: [e.REL_X, e.REL_Y, e.REL_WHEEL],
                }, name="Orbix Mouse")
            except UInputError as exc:
                raise OSError("Virtual mouse unavailable") from exc

    def pointer(self, action, x, y):
        from evdev import ecodes as e

        if self.mouse is None:
            self.open_mouse()
        if action == "move":
            if not (x or y):
                return
            if x:
                self.mouse.write(e.EV_REL, e.REL_X, x)
            if y:
                self.mouse.write(e.EV_REL, e.REL_Y, y)
        elif action == "scroll":
            self.mouse.write(e.EV_REL, e.REL_WHEEL, max(-10, min(10, y)))
        else:
            button = e.BTN_LEFT if action == "left" else e.BTN_RIGHT
            self.mouse.write(e.EV_KEY, button, 1)
            self.mouse.syn()
            self.mouse.write(e.EV_KEY, button, 0)
        self.mouse.syn()
