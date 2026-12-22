"""Wait for a desktop event before running a task."""
import asyncio
import re
import time

import psutil

from media import PREFIX
from windows import windows

KEYS = ("DOWN", "UP", "LEFT", "RIGHT", "PAGEUP", "PAGEDOWN", "SPACE", "HOME", "END", "TAB", "ESC", "ENTER")
TRIGGERS = ("media_end", "media_playing", "media_paused", "charging", "unplugged",
            "battery_below:N", "battery_above:N")


def validate(event):
    if not isinstance(event, str) or (event and event not in TRIGGERS[:5]
            and not re.fullmatch(r"battery_(below|above):(?:100|[1-9]?[0-9])", event)):
        raise ValueError("Unsupported trigger")


async def active_window():
    try:
        for _, app, uid, active in await windows():
            if active and uid:
                return app, uid
    except (OSError, TimeoutError):
        pass
    raise ValueError("Cannot verify the active window. Check Plasma or wmctrl and xprop.")


def battery_status():
    try:
        return psutil.sensors_battery()
    except (OSError, NotImplementedError):
        return None


def battery_matches(event, battery):
    if battery is None:
        raise ValueError("No battery sensor available")
    if event in ("charging", "unplugged"):
        if battery.power_plugged is None:
            raise ValueError("Charging state unavailable")
        return battery.power_plugged == (event == "charging")
    op, threshold = event.split(":")
    return battery.percent < int(threshold) if op == "battery_below" else battery.percent > int(threshold)


class Track:
    def __init__(self, player):
        self.owner = player.owner
        self.name = player.name
        self.last = player.timeline()
        if not self.last:
            raise ValueError("This player does not report a duration and position")
        self.sampled = time.monotonic()

    def ended(self, player):
        if player.owner != self.owner:
            raise ValueError("The player restarted")
        now = time.monotonic()
        current = player.timeline()
        remaining = self.last["durationMs"] - self.last["positionMs"]
        elapsed = now - self.sampled
        rate = self.last["rate"]
        near_end = 0 < rate and elapsed < 3 and remaining <= min(1800, 1000 * elapsed * rate + 350)
        if player.status == "Stopped" or (current and current["trackId"] != self.last["trackId"]):
            if near_end:
                return True
            raise ValueError("Playback stopped or changed before the end")
        if not current:
            raise ValueError("Player position unavailable")
        # A pause alone does not mean playback ended.
        left = current["durationMs"] - current["positionMs"]
        self.last, self.sampled = current, now
        return near_end and (left == 0 or (player.status == "Paused" and left <= 30))


async def wait(host, event, check, expected=None):
    if event == "media_end":
        playing = [p for p in await host.media.mpris.discover() if p.status == "Playing"]
        if len(playing) != 1:
            raise ValueError("Play exactly one track to watch its end")
        track = Track(playing[0])
        if expected and track.last["trackId"] != expected:
            raise ValueError("Track changed since review. Review the new track.")
        missing = 0
        while True:
            check()
            left = track.last["durationMs"] - track.last["positionMs"]
            rate = track.last["rate"]
            await asyncio.sleep(max(.12, min(1, left / (2500 * rate))) if rate > 0 else .6)
            player = await host.media.mpris.describe(PREFIX + track.name)
            if player is None:
                missing += 1
                if missing >= 3:
                    raise ValueError("Player disappeared before the end could be verified")
                continue
            missing = 0
            if track.ended(player):
                return
    while True:
        check()
        if event.startswith("media_"):
            state = "Playing" if event == "media_playing" else "Paused"
            if any(p.status == state for p in await host.media.mpris.discover()):
                return
            await asyncio.sleep(.6)
        else:
            if battery_matches(event, await asyncio.to_thread(battery_status)):
                return
            await asyncio.sleep(3)
