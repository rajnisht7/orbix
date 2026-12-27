"""Read browser tabs with AT-SPI."""
import asyncio
import re

from dbus_next import Message, MessageType
from dbus_next.aio import MessageBus

ROOT = ("org.a11y.atspi.Registry", "/org/a11y/atspi/accessible/root")
ACCESSIBLE = "org.a11y.atspi.Accessible"
ACTIVE, SELECTED = 1 << 1, 1 << 23
FRAME, WINDOW, TAB, STRIP = 23, 69, 37, 38
# Skip page content, popups and menus.
SKIP = {25, 28, 33, 34, 35, 41, 78, 82, 92, 93, 94, 95, 96}
PRIVATE = re.compile(r"private (window|browsing)|incognito|inprivate|guest window", re.I)


async def call(bus, node, member, interface=ACCESSIBLE, signature="", body=None):
    reply = await bus.call(Message(destination=node[0], path=node[1], interface=interface,
                                   member=member, signature=signature, body=body or []))
    if reply.message_type == MessageType.ERROR or not reply.body:
        raise OSError(reply.error_name or member)
    return reply.body[0]


class Strip:
    def __init__(self, bus):
        self.bus = bus

    async def get(self, node, member, default=None):
        try:
            return await call(self.bus, node, member)
        except OSError:
            return default

    async def name(self, node):
        prop = await call(self.bus, node, "Get", "org.freedesktop.DBus.Properties",
                          "ss", [ACCESSIBLE, "Name"])
        return prop.value

    async def state(self, node, bit):
        flags = await self.get(node, "GetState", [])
        return bool(flags and flags[0] & bit)

    async def frame(self, title):
        apps = await self.get(ROOT, "GetChildren", [])
        candidates = []
        for app in apps:
            for frame in await self.get(app, "GetChildren", []):
                if await self.get(frame, "GetRole") not in (FRAME, WINDOW):
                    continue
                if not await self.state(frame, ACTIVE):
                    continue
                name = await self.name(frame)
                if name and not PRIVATE.search(name) and (name in title or title in name):
                    candidates.append(frame)
        if len(candidates) != 1:
            raise OSError("Browser focus unavailable")
        return candidates[0]

    async def find(self, frame):
        pending = [frame]
        seen = set()
        while pending and len(seen) < 400:
            parent = pending.pop(0)
            if tuple(parent) in seen:
                continue
            seen.add(tuple(parent))
            children = await self.get(parent, "GetChildren", [])
            roles = await asyncio.gather(*(self.get(c, "GetRole") for c in children[:512]))
            tabs = [(parent, i, c) for i, (c, role) in enumerate(zip(children, roles)) if role == TAB]
            if tabs:
                return tabs
            for child, role in zip(children, roles):
                if role == STRIP:
                    pending.insert(0, child)
                elif role is not None and role not in SKIP:
                    pending.append(child)
        return []

    async def location(self, frame):
        pending, seen = [frame], set()
        urls = set()
        while pending and len(seen) < 400:
            parent = pending.pop(0)
            if tuple(parent) in seen:
                continue
            seen.add(tuple(parent))
            children = (await self.get(parent, "GetChildren", []))[:256]
            roles = await asyncio.gather(*(self.get(child, "GetRole") for child in children))
            for node, role in zip(children, roles):
                if role in (82, 95):
                    if not await self.state(node, 1 << 25):  # Showing
                        continue
                    attrs = await call(self.bus, node, "GetDocumentAttributes", "org.a11y.atspi.Document")
                    url = attrs.get("DocURL") or attrs.get("URI") or attrs.get("URL")
                    if not url:
                        url = await call(self.bus, node, "GetAttributeValue", "org.a11y.atspi.Document",
                                         "s", ["DocURL"])
                    urls.add(url)
                elif role is not None and role not in SKIP and role not in (TAB, STRIP):
                    pending.append(node)
        if not pending and len(urls) == 1:
            return urls.pop()
        return None

    async def run(self, title, target, allowed):
        if not title or PRIVATE.search(title):
            return []
        frame = await self.frame(title)
        if target == "url":
            return await self.location(frame) if allowed() else None
        items = await self.find(frame)
        if target is None:
            async def describe(item):
                _, index, node = item
                name = await self.name(node)
                return (name or "Untitled", index + 1, await self.state(node, SELECTED), tuple(node))
            return await asyncio.gather(*(describe(item) for item in items))
        for parent, index, node in items:
            if tuple(node) != target:
                continue
            if await self.state(node, SELECTED):
                return True
            if not await self.state(frame, ACTIVE) or not allowed():
                return False
            try:
                ok = await call(self.bus, parent, "SelectChild", "org.a11y.atspi.Selection", "i", [index])
            except OSError:
                ok = False
            if not ok and allowed():
                actions = await call(self.bus, node, "GetActions", "org.a11y.atspi.Action")
                for number, action in enumerate(actions):
                    if action[0].lower() in ("click", "activate", "select", "press", "switch"):
                        if allowed():
                            await call(self.bus, node, "DoAction", "org.a11y.atspi.Action", "i", [number])
                        break
            for _ in range(8):
                if await self.state(node, SELECTED):
                    return True
                await asyncio.sleep(.06)
            return False
        return False


async def query(title, target, allowed):
    buses = []
    try:
        async with asyncio.timeout(4):
            session = await MessageBus().connect()
            buses.append(session)
            address = await call(session, ("org.a11y.Bus", "/org/a11y/bus"), "GetAddress", "org.a11y.Bus")
            bus = await MessageBus(bus_address=address).connect()
            buses.append(bus)
            return await Strip(bus).run(title, target, allowed)
    except Exception:
        return [] if target is None else False
    finally:
        for bus in buses:
            bus.disconnect()
