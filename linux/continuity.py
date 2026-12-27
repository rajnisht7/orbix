"""Links shared with one paired phone."""
import asyncio
import json
import os
import re
import subprocess
from urllib.parse import parse_qs, urlsplit

import browse
import pages
import tabs
from desktop import BROWSER
from media import PATH, PLAYER
from windows import windows


def link(value):
    if (not isinstance(value, str) or not 1 <= len(value) <= 1200 or not value.isascii()
            or not value.isprintable() or any(c in value for c in ' \\<>"')):
        raise ValueError("Use an HTTP or HTTPS link up to 1200 characters")
    url = urlsplit(value)
    if (url.scheme not in ("http", "https") or not url.hostname or url.username is not None
            or "%" in url.netloc or url.port == 0):
        raise ValueError("Use a web address without credentials")
    return value


def video(address, seconds):
    url = urlsplit(link(address))
    if url.hostname == "youtu.be":
        key = url.path[1:]
    elif url.hostname in ("youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"):
        key = parse_qs(url.query).get("v", [""])[0] if url.path == "/watch" else url.path.removeprefix("/shorts/")
    else:
        return None
    if re.fullmatch("[a-zA-Z0-9_-]{11}", key):
        return f"https://www.youtube.com/watch?v={key}&t={seconds}s"


async def watching(bus, pause, allowed):
    choices = []
    for player in await bus.discover():
        timeline = player.timeline()
        if "positionMs" not in timeline:
            continue
        try:
            url = video(player.metadata("xesam:url"), timeline["positionMs"] // 1000)
        except ValueError:
            continue
        if url:
            choices.append((player, url))
    playing = [pair for pair in choices if pair[0].status == "Playing"]
    if len(playing or choices) != 1:
        raise ValueError("Choose one YouTube video with a readable URL and timeline on Linux")
    player, url = (playing or choices)[0]
    if pause and playing:
        current = await bus.describe("org.mpris.MediaPlayer2." + player.name)
        if (not current or not allowed() or not current.timeline().get("trackId")
                or current.timeline()["trackId"] != player.timeline().get("trackId")):
            raise ValueError("Playback changed. Refresh and try again")
        if current.status == "Playing":
            await bus.call(player.owner, PATH, PLAYER, "Pause")
    return url


class Continuity:
    def __init__(self, folder):
        self.path = folder / "continuity.json"
        self.enabled = set()
        self.data = json.loads(self.path.read_text()) if self.path.exists() else {}
        self.revision = 0

    def get(self, owner):
        return self.data.get(owner, dict(saved=[], recent=[], history=False, received=[]))

    def store(self, owner, state):
        data = self.data.copy()
        if state is None:
            self.enabled.discard(owner)
            data.pop(owner, None)
        else:
            data[owner] = state
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data))
        tmp.chmod(0o600)
        os.replace(tmp, self.path)
        self.data = data
        self.revision += 1

    def change(self, owner, op, value, ticket=None):
        state = self.get(owner).copy()
        if ticket is not None:
            if not isinstance(ticket, str) or not re.fullmatch("[a-f0-9-]{36}", ticket):
                raise ValueError("Invalid sync ID")
            if ticket in state["received"]:
                return
            state["received"] = [ticket, *state["received"][:63]]
        if op == "history" and type(value) is bool:
            state["history"] = value
            if not value:
                state["recent"] = []
        elif op == "clear":
            state["recent"] = []
        elif op in ("save", "recent", "delete"):
            link(value)
            if op == "delete":
                for field in ("saved", "recent"):
                    state[field] = [item for item in state[field] if item != value]
            else:
                field = "saved" if op == "save" else "recent"
                if field == "recent" and not state["history"]:
                    return
                items = [item for item in state[field] if item != value]
                if field == "saved" and len(items) >= 50:
                    raise ValueError("Reading list full. Delete a link first.")
                state[field] = [value, *items[:49 if field == "saved" else 19]]
        else:
            raise ValueError("Unknown operation")
        self.store(owner, state)


class Session:
    def __init__(self, host, owner, apps):
        self.host, self.owner, self.apps = host, owner, apps
        self.book = host.continuity
        self.targets = {}
        self.known = {}

    def allowed(self):
        return self.owner in self.book.enabled and self.apps()

    async def open(self, address, browser, private):
        if browser == "default" and not private:
            args = ["xdg-open", address]
            target = self.known.pop(address, None)
            if target:
                try:
                    _, current = await pages.resolve(self.host, target, self.allowed)
                    if current == address:
                        self.known[address] = target
                        return "Existing tab selected"
                except (OSError, ValueError):
                    pass
            try:
                candidates = await windows()
            except (OSError, subprocess.SubprocessError):
                candidates = []
            for title, app, _, active in candidates:
                if active and BROWSER.search(app) and not tabs.PRIVATE.search(title):
                    if await tabs.query(title, "url", self.allowed) == address:
                        return "Already open"
        else:
            args = await asyncio.to_thread(browse.destination, browser, "private" if private else "normal", address)
        return await asyncio.to_thread(browse.start, args, self.allowed)

    async def run(self, msg, send):
        op = msg.get("op")
        if self.owner not in self.book.enabled or self.owner not in self.host.devices:
            raise ValueError("Enable Continuity on Linux")
        value = msg.get("value")
        if op in ("save", "delete", "clear", "history", "list"):
            if op != "list":
                self.book.change(self.owner, op, value, msg.get("ticket"))
            state = self.book.get(self.owner)
            for field in ("saved", "recent"):
                for item in state[field]:
                    if self.owner not in self.book.enabled:
                        raise ValueError("Continuity disabled")
                    await send(dict(row=field, url=item))
            return dict(history=state["history"], ticket=msg.get("ticket", ""))
        if not self.allowed():
            raise ValueError("Enable Apps & keyboard on Linux")
        if op == "tabs":
            self.targets = await pages.inventory(self.host, self.allowed)
            for token, (title, label, _) in list(self.targets.items())[:150]:
                if not self.allowed():
                    raise ValueError("Access disabled")
                await send(dict(row="tab", title=title, label=label, token=token))
            return dict(note="Select a tab" if self.targets else "No readable tabs")
        if op == "tab" and isinstance(value, str) and value in self.targets:
            target = self.targets[value][2]
            _, address = await pages.resolve(self.host, target, self.allowed)
            self.known[link(address)] = target
            if len(self.known) > 50:
                del self.known[next(iter(self.known))]
        elif op == "watch":
            address = await watching(self.host.media.mpris, msg.get("pause") is True, self.allowed)
        elif op == "open" and isinstance(msg.get("browser"), str) and type(msg.get("private")) is bool:
            address = link(value)
            note = await self.open(address, msg["browser"], msg["private"])
            if self.allowed() and not msg["private"]:
                self.book.change(self.owner, "recent", address)
            return dict(note=note)
        else:
            raise ValueError("Refresh and try again")
        if not self.allowed():
            raise ValueError("Access disabled")
        self.book.change(self.owner, "recent", address)
        return dict(url=address)

    async def handle(self, msg, send):
        serial = msg.get("serial")
        if type(serial) is not int:
            return

        async def emit(data):
            await send(dict(data, type="continuity", serial=serial))

        try:
            result = await asyncio.wait_for(self.run(msg, emit), 40)
        except ValueError as error:
            result = dict(error=str(error)[:160])
        except Exception:
            result = dict(error="Could not complete handoff. Check browser and media access.")
        await emit(result)
