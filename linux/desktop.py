import asyncio
import json
import re
import secrets
import subprocess

import tabs
from tab_scan import Slot, TabScan, WindowChanged
from launcher import installed, launch
from windows import windows

BROWSER = re.compile(r"firefox|chrom(e|ium)|brave|msedge|microsoft-edge|vivaldi|opera|librewolf|zen-browser", re.I)
PAGES = ("apps", "windows", "browsers", "tabs")
ACTIONS = {"launch": "apps", "focus": "windows", "openTabs": "browsers", "activate": "tabs"}


def frames(serial, page, rows, note=""):
    base = {"type": "desktop", "serial": serial, "page": page, "note": note}
    result, chunk, size = [], [], 0
    for row in rows:
        length = len(json.dumps(row)) + 2
        if chunk and size + length > 3400:
            result.append({**base, "rows": chunk, "more": True})
            chunk, size = [], 0
        chunk.append(row)
        size += length
    result.append({**base, "rows": chunk, "more": False})
    return result


class Desktop:
    def __init__(self, keyboard, lock=None):
        self.keyboard = keyboard
        self.lock = lock or asyncio.Lock()
        self.targets = {page: {} for page in PAGES}

    def listing(self, serial, page, entries, note=""):
        records = []
        self.targets[page].clear()
        for title, detail, target in entries:
            key = secrets.token_urlsafe(12)
            self.targets[page][key] = target
            records.append([key, str(title)[:165], str(detail)[:80]])
        return frames(serial, page, records, note)

    async def execute(self, request, allowed):
        op, serial = request.get("op"), request.get("serial")
        if not isinstance(op, str) or type(serial) is not int or not 0 <= serial <= 2147483647:
            raise ValueError
        if not allowed():
            return frames(serial, "denied", [], "Select your phone on Linux and enable Apps access.")
        if op == "apps":
            return self.listing(serial, op, await asyncio.to_thread(installed))
        if op == "windows":
            rows = await windows()
            entries = [(title or app, app + (" · Active" if active else ""), (uid, app))
                       for title, app, uid, active in rows]
            return self.listing(serial, op, entries)
        if op == "browsers":
            self.targets["tabs"].clear()
            entries = []
            for title, app, uid, active in await windows():
                if BROWSER.search(app) and not tabs.PRIVATE.search(title):
                    label = f"{app} · Window {len(entries) + 1}" + (" · Active" if active else "")
                    entries.append((title or app, label, (uid, app)))
            return self.listing(serial, op, entries, "If needed, Orbix briefly cycles tabs to read their titles." if entries else "No browser windows found.")
        key = request.get("id")
        if op not in ACTIONS or not isinstance(key, str):
            raise ValueError
        target = self.targets[ACTIONS[op]].get(key)
        if target is None:
            return frames(serial, "error", [], "List changed. Refresh and select again.")
        if op == "launch":
            await asyncio.to_thread(launch, target)
            return frames(serial, "done", [], "Launch requested")
        async with self.lock:
            if not allowed():
                return frames(serial, "denied", [], "Apps access disabled.")
            uid, app = target[:2]
            await windows(uid)
            if op == "focus":
                return frames(serial, "done", [], "Window selected")
            for _ in range(8):
                await asyncio.sleep(.08)
                match = next((title for title, kind, wid, active in await windows()
                              if active and wid == uid and kind == app), None)
                if match is not None:
                    break
            if match is None or tabs.PRIVATE.search(match) or not allowed():
                return frames(serial, "error", [], "Could not confirm browser focus. Refresh and retry.")
            scan = TabScan(self.keyboard, windows, uid, app, allowed)
            if op == "openTabs":
                self.targets["tabs"].clear()
                rows = await tabs.query(match, None, allowed)
                note = f"{app[:45]} · {len(rows)} tabs"
                if not rows and allowed():
                    try:
                        rows, complete = await scan.read()
                    except WindowChanged:
                        return frames(serial, "error", [], "Focus or title changed. Keep the browser active and retry.")
                    except OSError:
                        return frames(serial, "error", [], "Cannot read tabs. Check keyboard access to /dev/uinput.")
                    note = "Window titles · Refresh after changes" if complete else "Partial list · Refresh to retry"
                entries = [(title, f"Tab {pos}" + (" · Active" if active else ""), (uid, app, node))
                           for title, pos, active, node in rows]
                return self.listing(serial, "tabs", entries, note)
            node = target[2]
            if isinstance(node, Slot):
                if await scan.select(node):
                    return frames(serial, "done", [], "Tab selected")
                return frames(serial, "error", [], "Tabs changed. Refresh the list before selecting again.")
            if await tabs.query(match, node, allowed):
                return frames(serial, "done", [], "Tab selected")
            return frames(serial, "error", [], "Tab closed or unavailable. Refresh and try again.")

    async def respond(self, request, allowed, send):
        try:
            replies = await self.execute(request, allowed)
        except (ValueError, TypeError, AttributeError, KeyError, OSError, subprocess.SubprocessError):
            reason = {
                "launch": "Could not launch this app. Refresh the list and check gio.",
                "windows": "Window list unavailable. Use Plasma 6 or install wmctrl on X11.",
                "browsers": "Browser windows unavailable. Use Plasma 6 or wmctrl on X11.",
                "openTabs": "Window unavailable. Refresh the browser list.",
                "activate": "Check the window and /dev/uinput access for shortcuts.",
                "focus": "Window closed or unavailable. Refresh and try again.",
            }.get(str(request.get("op")), "Desktop request failed. Try refreshing.")
            serial = request.get("serial")
            replies = frames(serial if type(serial) is int else 0, "error", [], reason)
        for reply in replies:
            if not allowed() and reply["page"] != "denied":
                await send(frames(reply["serial"], "denied", [], "Apps access disabled on Linux.")[0])
                return
            await send(reply)
