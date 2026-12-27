"""Desktop actions for confirmed agent tasks."""
import asyncio
import re

from events import active_window
from keyboard import KEYS
from windows import windows

INPUTS = {
    "close_window": "unique app or window name, or active. Never use for managed private windows",
    "hotkey": "one keyboard key or shortcut e.g. CTRL+SHIFT+T. Modifiers CTRL ALT SHIFT META",
    "move_pointer": "relative x,y in pixels from -2048 to 2048",
    "click": ["left", "right"],
    "scroll": "signed wheel ticks from -10 to 10, positive up",
}
MODS = {"CTRL": 1, "ALT": 2, "SHIFT": 4, "META": 8}


def chord(value):
    *mods, key = value.upper().split("+")
    if key not in KEYS or len(set(mods)) != len(mods) or not set(mods) <= MODS.keys():
        raise ValueError("Invalid keyboard shortcut")
    return key, sum(MODS[mod] for mod in mods)


def validate(action, value):
    if not value or len(value) > 80 or not value.isprintable():
        raise ValueError("Check the desktop target")
    if action == "hotkey":
        chord(value)
    if action == "click" and value not in INPUTS["click"]:
        raise ValueError("Choose left or right")
    if action == "move_pointer":
        if not re.fullmatch(r"-?[0-9]{1,4},-?[0-9]{1,4}", value) or any(
                abs(int(n)) > 2048 for n in value.split(",")):
            raise ValueError("Invalid relative movement")
    if action == "scroll" and not re.fullmatch(r"[+-]?(?:10|[1-9])", value):
        raise ValueError("Choose one to ten wheel ticks")


async def close_window(host, value, allowed):
    rows = await windows()
    if value.casefold() == "active":
        matches = [r for r in rows if r[3]]
    else:
        pattern = re.compile(r"(?<!\w)" + re.escape(value) + r"(?!\w)", re.I)
        matches = [r for r in rows if pattern.search(r[1])]
        if not matches:
            matches = [r for r in rows if r[0].casefold() == value.casefold()]
    if len(matches) != 1:
        raise ValueError("Choose a single window. Nothing closed.")
    _, app, uid, focused = matches[0]
    allowed()
    if not focused:
        await windows(uid)
    await asyncio.to_thread(host.keyboard.open)
    for _ in range(8):
        if await active_window() == (app, uid):
            break
        await asyncio.sleep(.08)
    else:
        raise ValueError("Could not verify focus. Nothing closed.")
    allowed()
    await asyncio.to_thread(host.keyboard.press, "F4", 2, allowed)
    for _ in range(12):
        await asyncio.sleep(.12)
        allowed()
        if not any(row[2] == uid for row in await windows()):
            return "Window closed"
    raise ValueError("Close requested once. Check the window for a save prompt.")


async def execute(host, action, value, allowed):
    validate(action, value)
    async with host.focus_lock:
        allowed()
        if action == "close_window" or (action == "hotkey" and chord(value) == ("F4", 2)):
            return await close_window(host, value if action == "close_window" else "active", allowed)
        target = await active_window()
        if action == "hotkey":
            await asyncio.to_thread(host.keyboard.open)
        if target != await active_window():
            raise ValueError("Focus changed. Input cancelled.")
        allowed()
        if action == "hotkey":
            await asyncio.to_thread(host.keyboard.press, *chord(value), allowed)
            return "Shortcut sent"
        if action == "move_pointer":
            x, y = map(int, value.split(","))
            event = dict(type="move", x=x, y=y)
        elif action == "scroll":
            event = dict(type="scroll", y=int(value))
        else:
            event = dict(type=value)
        host.controls.apply(event)
        return "Pointer input sent"
