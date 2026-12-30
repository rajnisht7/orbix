import time
from evdev import UInput, ecodes
from evdev.uinput import UInputError

KEYS = set("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")
KEYS.update(f"F{i}" for i in range(1, 13))
KEYS.update("""
    ESC TAB CAPSLOCK SPACE ENTER BACKSPACE DELETE INSERT HOME END PAGEUP PAGEDOWN
    LEFT UP RIGHT DOWN MINUS EQUAL LEFTBRACE RIGHTBRACE BACKSLASH SEMICOLON
    APOSTROPHE GRAVE COMMA DOT SLASH SYSRQ PAUSE SCROLLLOCK NUMLOCK
    KP0 KP1 KP2 KP3 KP4 KP5 KP6 KP7 KP8 KP9 KPDOT KPSLASH KPASTERISK KPMINUS KPPLUS KPENTER
""".split())
MODIFIERS = ("LEFTCTRL", "LEFTALT", "LEFTSHIFT", "LEFTMETA")
CODES = {name: getattr(ecodes, "KEY_" + name) for name in KEYS.union(MODIFIERS)}


class Keyboard:
    def __init__(self):
        self.device = None

    def open(self):
        if self.device is None:
            try:
                self.device = UInput({ecodes.EV_KEY: list(CODES.values())}, name="Orbix Keyboard")
            except UInputError as error:
                raise OSError("Keyboard unavailable") from error
            time.sleep(.25)

    def press(self, key, modifiers, allowed):
        if not isinstance(key, str) or key not in CODES or type(modifiers) is not int or not 0 <= modifiers < 16:
            raise ValueError("Invalid key")
        self.open()
        if not allowed():
            return
        keys = [mod for i, mod in enumerate(MODIFIERS) if modifiers & (1 << i) and mod != key]
        pressed = []
        try:
            for name in keys + [key]:
                self.device.write(ecodes.EV_KEY, CODES[name], 1)
                pressed.append(name)
                self.device.syn()
        finally:
            for name in reversed(pressed):
                self.device.write(ecodes.EV_KEY, CODES[name], 0)
                self.device.syn()

    def type_text(self, text, allowed):
        from computer import KEYS, PLAIN, SHIFT

        if not isinstance(text, str) or not 1 <= len(text) <= 120:
            raise ValueError("Invalid edit")
        strokes = []
        for ch in text:
            if ch in "\b\n\t":
                strokes.append(({"\b": "BACKSPACE", "\n": "ENTER", "\t": "TAB"}[ch], 0))
            elif ch.isascii() and ch.isalpha():
                strokes.append((ch.upper(), 4 if ch.isupper() else 0))
            elif ch in SHIFT:
                strokes.append((KEYS[SHIFT.index(ch)], 4))
            elif ch in PLAIN:
                strokes.append((KEYS[PLAIN.index(ch)], 0))
            else:
                raise ValueError("Unsupported character")
        for key, modifiers in strokes:
            if not allowed():
                raise ValueError("Keyboard access ended")
            self.press(key, modifiers, allowed)

    def close(self):
        if self.device:
            self.device.close()
            self.device = None
