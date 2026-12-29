"""Describe controls and verify changes on the laptop."""
import asyncio
import subprocess

import desktop_actions
import events
import radios
from monitor import Monitor
from media import PATH, PLAYER, PREFIX, set_speed

LEVELS = {"volume", "brightness"}
DELTAS = {"volume_by", "brightness_by"}
MEDIA = {"play", "pause", "seek_percent", "seek_seconds", "speed"}
ACTIONS = DELTAS | MEDIA | {"wait", "match_level", "mute_on", "mute_off"}
INPUTS = {
    **desktop_actions.INPUTS, "clipboard_sync": ["on", "off"],
    "volume": "0..100", "brightness": "1..100",
    "volume_by": "signed percentage points", "brightness_by": "signed percentage points",
    "speed": "playback multiplier 0.25..4, subject to player support",
    "seek_seconds": "absolute position in seconds, 0..86400",
    "wait": "wait 1..300 seconds between actions",
    "match_level": "target|source, target volume or brightness, source volume, brightness or battery",
    "open_link": "exact HTTP(S) URL from request",
    "ensure_app": "focus if open, otherwise launch and wait for app",
    "seek_percent": "0..99 percent of current track",
    "mute": "toggle", "playPause": "toggle",
    "app_action": "exact app name|control ID from app observation, requires review",
    "launch": "installed app", "focus": "window", "tab": "tab title",
    "web_search": "query", "youtube_search": "query", "youtube_if_open": "query",
    "wifi_switch": "saved profile", "bluetooth_connect": "paired device",
    "browse": "browser|mode|kind|target",
}
LEVEL_CHECKS = {f"{field}_{op}" for field in ("volume", "brightness", "battery", "ram", "disk")
                for op in ("above", "below")}
FLAGS = {"muted", "unmuted", "media_playing", "media_paused", "charging", "unplugged"}
NETWORK = {"wifi_on", "wifi_off", "bluetooth_on", "bluetooth_off"}
DESKTOP = {"tab_open", "tab_missing", "app_open", "app_missing"}
OPPOSITE = {"tab_open": "tab_missing", "app_open": "app_missing", "muted": "unmuted",
            "wifi_on": "wifi_off", "bluetooth_on": "bluetooth_off", "charging": "unplugged"}
OPPOSITE.update({v: k for k, v in OPPOSITE.items()})


def describe(actions, sites, shortcuts, battery):
    choices = {"close_site": sorted(set(sites) - {"shorts"}), "site": sorted(sites), "shortcut": sorted(shortcuts), "key": events.KEYS}
    checks = LEVEL_CHECKS | FLAGS | {"always"}
    if "tab" in actions:
        checks |= DESKTOP
    if "wifi_on" in actions:
        checks |= NETWORK
    if not battery:
        checks -= {"battery_above", "battery_below", "charging", "unplugged"}
    return dict(tools={a: choices.get(a, INPUTS.get(a, "")) for a in actions},
                conditions=sorted(checks), maxSteps=10)


async def read_controls(host):
    try:
        state = await asyncio.to_thread(host.controls.state)
    except (OSError, ValueError, subprocess.SubprocessError):
        return {}
    if not isinstance(state, dict):
        return {}
    return {k: v for k, v in state.items() if (k in LEVELS and type(v) is int)
            or (k == "muted" and type(v) is bool)}


async def condition(host, name, match):
    if name in NETWORK:
        read = radios.wifi if name.startswith("wifi") else radios.bluetooth
        enabled, _ = await asyncio.to_thread(read)
        return enabled == name.endswith("_on")
    if name.startswith("media_"):
        players = await host.media.mpris.discover()
        return any(p.status.lower() == name[6:] for p in players)
    if name in ("charging", "unplugged"):
        return events.battery_matches(name, await asyncio.to_thread(events.battery_status))
    if name in ("muted", "unmuted"):
        state = await read_controls(host)
        if "muted" not in state:
            raise ValueError("Mute status unavailable")
        return state["muted"] == (name == "muted")
    field, op = name.rsplit("_", 1)
    if field in LEVELS:
        state = await read_controls(host)
    else:
        state = await asyncio.to_thread(Monitor().sample)
    if field not in state:
        raise ValueError(f"{field} reading unavailable")
    return state[field] < int(match) if op == "below" else state[field] > int(match)


async def adjust(host, action, value, allowed):
    field = action.removesuffix("_by")
    if field in LEVELS:
        wanted = int(value)
        if action in DELTAS:
            before = await read_controls(host)
            if field not in before:
                raise ValueError(f"Cannot read {field}")
            wanted = min(100, max(int(field == "brightness"), before[field] + wanted))
        message = dict(type=field, value=wanted, confirmed=True)
    else:
        field = "muted"
        wanted = action == "mute_on"
        message = dict(type="set_mute", value=wanted, confirmed=True)
    allowed()
    state = await asyncio.to_thread(host.controls.apply, message)
    for attempt in range(4):
        allowed()
        if isinstance(state, dict) and state.get(field) == wanted:
            suffix = "" if field == "muted" else "%"
            return f"Verified {field} {wanted}{suffix}"
        if attempt < 3:
            await asyncio.sleep(.15)
            allowed()
            state = await read_controls(host)
    raise ValueError(f"Could not verify {field}. Check the laptop.")


async def playback(host, action, value, allowed):
    bus = host.media.mpris
    players = [p for p in await bus.discover() if p.status in ("Playing", "Paused")]
    active = [p for p in players if p.status == "Playing"] or players
    if len(active) != 1:
        raise ValueError("Select one active player first")
    player = active[0]
    allowed()
    timeline = player.timeline()
    if action == "speed":
        await set_speed(bus, player, float(value), player.speed().get("speedId"), allowed)
        return f"Verified playback speed {float(value):g}x"
    if action in ("seek_percent", "seek_seconds"):
        if not timeline.get("canSeek"):
            raise ValueError("This player cannot seek")
        position = (timeline["durationMs"] * int(value) // 100 if action == "seek_percent"
                    else int(value) * 1000)
        if position >= timeline["durationMs"]:
            raise ValueError("Position outside track")
        await bus.seek(player, position)
    else:
        wanted = "Playing" if action == "play" else "Paused"
        if player.status == wanted:
            return "Already " + wanted.lower()
        if not player.properties.get("CanControl", True) or not player.properties.get("Can" + action.title(), True):
            raise ValueError("Player does not support " + action)
        await bus.call(player.owner, PATH, PLAYER, action.title())
    for _ in range(5):
        await asyncio.sleep(.15)
        allowed()
        current = await bus.describe(PREFIX + player.name)
        if not current or current.owner != player.owner:
            raise ValueError("Player changed during the action")
        now = current.timeline()
        if timeline and now.get("trackId") != timeline["trackId"]:
            raise ValueError("Track changed during the action")
        if action not in ("seek_seconds", "seek_percent"):
            if current.status == wanted:
                return "Verified " + wanted.lower()
        else:
            if abs(now["positionMs"] - position) <= 1200:
                return f"Verified seek to {value}" + ("%" if action == "seek_percent" else " s")
    raise ValueError("Player did not confirm " + action)
