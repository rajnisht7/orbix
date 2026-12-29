"""Follow playback belonging exclusively to the new KWin output."""
import asyncio
import json
import os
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


def locations(windows, pid):
    # Browsers often use a separate audio process.
    for _ in range(8):
        if not 1 < pid < 2**31:
            break
        if pid in windows:
            return windows[pid]
        try:
            pid = psutil.Process(pid).ppid()
        except psutil.Error:
            break
    return set()


class DisplayOutput:
    def __init__(self, output, pactl):
        self.output = output
        self.pactl = pactl
        self.name = "orbix_display_" + secrets.token_hex(6)
        self.windows = {}
        self.moved = {}
        self.status = 0
        self.changed = asyncio.Event()
        self.watcher = None
        self.available = False

    def update(self, payload):
        screens, rows = json.loads(payload)["rows"]
        self.available = self.output in screens
        self.windows = {}
        for pid, screen in rows:
            self.windows.setdefault(pid, set()).add(screen)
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

    async def sync(self, restore=False):
        sinks = await self.pactl("list", "short", "sinks")
        names = {s[0]: s[1] for s in map(str.split, sinks.splitlines()) if len(s) >= 2}
        if self.name not in names.values():
            raise RuntimeError("Phone output disappeared")
        inputs = json.loads(await self.pactl("--format=json", "list", "sink-inputs"))
        active = set()
        mixed = False
        for stream in inputs:
            index = stream["index"]
            current = names.get(str(stream["sink"]))
            props = stream.get("properties", {})
            pid = str(props.get("application.process.id", ""))
            key = (index, pid, str(stream.get("client")))
            active.add(key)
            places = locations(self.windows, int(pid)) if pid.isdecimal() and not restore else set()
            wanted = places == {self.output} and self.available
            mixed |= len(places) > 1 and self.output in places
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
                    await asyncio.wait_for(self.changed.wait(), 3)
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
