"""Follow playback belonging exclusively to the new KWin output."""
import asyncio
import json
import os
import re
import secrets
from contextlib import suppress

import psutil

from windows import kwin


async def outputs():
    if "KDE" not in os.getenv("XDG_CURRENT_DESKTOP", "").upper() and not os.getenv("KDE_FULL_SESSION"):
        return set()
    try:
        screens, _ = await kwin(audio_outputs=True)
        return set(screens)
    except Exception:
        return set()


def new_output(before, after):
    added = after - before
    if before and before <= after and len(added) == 1:
        name = next(iter(added))
        if name.startswith("Virtual-"):
            return name
    return None


def window_pid(windows, pid):
    # Browsers often use a separate audio process.
    for _ in range(8):
        if not 1 < pid < 2**31:
            break
        if pid in windows:
            return pid
        try:
            pid = psutil.Process(pid).ppid()
        except psutil.Error:
            break
    return None


def locations(windows, pid):
    return windows.get(window_pid(windows, pid), set())


def browser(value):
    name = str(value).casefold().strip().rsplit("/", 1)[-1].removesuffix(".desktop").rsplit(".", 1)[-1]
    for suffix in ("-browser", "-stable", "-beta", "-nightly", "-bin", "-esr"):
        name = name.removesuffix(suffix)
    aliases = {"bravebrowser": "brave", "brave browser": "brave", "google-chrome": "chrome",
               "google chrome": "chrome", "microsoft-edge": "msedge", "microsoft edge": "msedge"}
    name = aliases.get(name, name).removesuffix("-browser")
    return name if name in {"brave", "chrome", "chromium", "firefox", "msedge", "vivaldi"} else ""


def title_key(value):
    title = " ".join(str(value).casefold().split()).lstrip("▶🔊 ")
    return re.sub(r"^\(\d+\) +", "", title)


def title_location(rows, title):
    title = title_key(title)
    if len(title) < 4 or title in {"playback", "audio", "video", "youtube", "audio stream"}:
        return set()
    return {screen for screen, caption in rows
            if caption == title or caption.startswith(tuple(title + end for end in (" - ", " | ", " – ", " \u2014 ")))}


async def playing_titles():
    from media import Mpris
    player = Mpris()
    result = {}
    try:
        async with asyncio.timeout(.5):
            for item in await player.discover():
                if item.status != "Playing" or not item.title:
                    continue
                reply = await player.call("org.freedesktop.DBus", "/org/freedesktop/DBus",
                                          "org.freedesktop.DBus", "GetConnectionUnixProcessID", "s", [item.owner])
                result.setdefault(reply.body[0], set()).add(item.title)
    except (OSError, ValueError, EOFError):
        return {}
    finally:
        player.close()
    return result


class DisplayOutput:
    def __init__(self, output, pactl, profile_label=None):
        self.profile_label = profile_label
        self.output = output
        self.pactl = pactl
        self.name = "orbix_display_" + secrets.token_hex(6)
        self.windows = {}
        self.captions = {}
        self.browsers = {}
        self.dedicated = set()
        self.include_shared = False
        self.moved = {}
        self.status = 0
        self.changed = asyncio.Event()
        self.watcher = None
        self.available = False

    def update(self, payload):
        screens, rows = json.loads(payload)["rows"]
        self.available = self.output in screens
        self.windows = {}
        self.captions = {}
        self.browsers = {}
        self.dedicated.clear()
        for pid, screen, *details in rows:
            self.windows.setdefault(pid, set()).add(screen)
            if details:
                app, title = details
                self.captions.setdefault(pid, []).append((screen, title_key(title)))
                if app.lower() == self.profile_label:
                    self.dedicated.add(pid)
                family = browser(app)
                if family:
                    self.browsers.setdefault(family, set()).add(pid)
        self.changed.set()

    async def start(self):
        self.watcher = asyncio.create_task(kwin(changed=self.update, audio_outputs=True))
        self.watcher.add_done_callback(lambda _: self.changed.set())
        await asyncio.wait_for(self.changed.wait(), 4)
        self.check()

    def check(self):
        if not self.available or self.watcher.done():
            raise RuntimeError("Second monitor audio needs a live Plasma 6 window list")

    async def events(self):
        proc = await asyncio.create_subprocess_exec("pactl", "subscribe", stdout=asyncio.subprocess.PIPE,
                                                     env={**os.environ, "LC_ALL": "C"})
        try:
            while line := await proc.stdout.readline():
                if b"on sink-input " in line or b"on sink " in line:
                    self.changed.set()
        finally:
            with suppress(ProcessLookupError):
                proc.kill()
            await proc.wait()

    async def move(self, index, output):
        await self.pactl("move-sink-input", str(index), output)

    def owners(self, props):
        label = props.get("orbix.display")
        if label and label != self.profile_label:
            return set()
        if label and self.dedicated:
            return self.dedicated.copy()
        for key in ("application.process.id", "pipewire.sec.pid"):
            pid = str(props.get(key, ""))
            if pid.isdecimal() and len(pid) <= 10:
                found = window_pid(self.windows, int(pid))
                if found:
                    return {found}
        if label:
            # Never assign tagged playback by the browser's shared name.
            return set()
        for key in ("application.process.binary", "application.name", "application.id"):
            family = browser(props.get(key, ""))
            if family in self.browsers:
                return self.browsers[family]
        return set()

    async def sync(self, restore=False):
        sinks = await self.pactl("list", "short", "sinks")
        names = {s[0]: s[1] for s in map(str.split, sinks.splitlines()) if len(s) >= 2}
        if self.name not in names.values():
            raise RuntimeError("Phone output disappeared")
        inputs = json.loads(await self.pactl("--format=json", "list", "sink-inputs"))
        active = set()
        mixed = False
        owners = [self.owners(s.get("properties", {})) if not restore else set() for s in inputs]
        audible = [ids for ids, stream in zip(owners, inputs)
                   if not stream.get("corked") and not stream.get("mute")]
        titles = None
        for stream, pids in zip(inputs, owners):
            index = stream["index"]
            current = names.get(str(stream["sink"]))
            props = stream.get("properties", {})
            pid = str(props.get("application.process.id", ""))
            key = (index, pid, str(stream.get("client")))
            active.add(key)
            places = {screen for owner in pids for screen in self.windows.get(owner, ())}
            if len(places) > 1 and self.output in places:
                rows = [row for owner in pids for row in self.captions.get(owner, ())]
                match = title_location(rows, props.get("media.name", ""))
                if (not match and rows and not stream.get("corked") and not stream.get("mute")
                        and sum(bool(ids & pids) for ids in audible) == 1):
                    if titles is None:
                        titles = await playing_titles()
                    hints = {t for owner in pids for t in titles.get(owner, ())}
                    if len(hints) == 1:
                        match = title_location(rows, next(iter(hints)))
                if len(match) == 1:
                    places = match
                else:
                    mixed = True
                    if self.include_shared:
                        places = {self.output}
            wanted = places == {self.output} and self.available
            if current == self.name:
                if key not in self.moved and not restore:
                    raise RuntimeError("Unexpected playback on the phone output")
                if key in self.moved and not wanted:
                    previous = self.moved[key]
                    if previous not in names.values():
                        previous = await self.pactl("get-default-sink")
                    await self.move(index, previous)
                    del self.moved[key]
            elif wanted and current and not current.startswith("orbix_"):
                self.moved[key] = current
                await self.move(index, self.name)
            else:
                self.moved.pop(key, None)
        self.moved = {k: v for k, v in self.moved.items() if k in active}
        self.status = (1 if self.moved else 0) | (2 if mixed else 0)

    async def follow(self):
        events = asyncio.create_task(self.events())
        try:
            while True:
                await asyncio.sleep(.04)
                self.changed.clear()
                self.check()
                try:
                    await self.sync()
                except RuntimeError:
                    # An input can disappear between listing and moving.
                    await asyncio.sleep(.1)
                    await self.sync()
                with suppress(TimeoutError):
                    await asyncio.wait_for(self.changed.wait(), .8 if any(len(v) > 1 for v in self.windows.values()) else 3)
        finally:
            events.cancel()
            await asyncio.gather(events, return_exceptions=True)

    async def close(self):
        if self.watcher:
            self.watcher.cancel()
        if self.moved:
            with suppress(OSError, RuntimeError, TimeoutError, ValueError):
                await self.sync(restore=True)
        if self.watcher:
            await asyncio.gather(self.watcher, return_exceptions=True)
