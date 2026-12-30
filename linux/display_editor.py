"""Check the touched window and focused editor without reading its contents."""
import asyncio
import io
import json
import time

from PIL import Image, ImageChops
from dbus_next import Message, MessageType
from dbus_next.aio import MessageBus

from computer import KEYS, PLAIN, SHIFT
from tabs import ACCESSIBLE, ACTIVE, ROOT, Strip, call
from windows import kwin

EDITABLE, FOCUSED = 1 << 7, 1 << 12
COMPONENT = "org.a11y.atspi.Component"
DBUS = ("org.freedesktop.DBus", "/org/freedesktop/DBus")
CARET = object()


def caret_band(frame, row, point, size):
    """Keep only a narrow strip of the tapped window, in stream coordinates."""
    if not frame or not next(coordinates(row, point, size), None):
        return None
    _, _, left, top, width, height, x, y, w, h = row
    with Image.open(io.BytesIO(frame)) as image:
        image.draft("L", image.size)
        sx, sy = image.width / width, image.height / height
        line = round(point[1] * image.height / size[1])
        box = (max(0, round((x - left) * sx)), max(0, round((y - top) * sy), line - 42),
               min(image.width, round((x + w - left) * sx)),
               min(image.height, round((y + h - top) * sy), line + 43))
        if box[0] >= box[2] or box[1] >= box[3]:
            return None
        return image.crop(box).convert("L"), line - box[1]


def caret_changed(before, after):
    if before is None or after is None or before[0].size != after[0].size:
        return False
    delta = ImageChops.difference(before[0], after[0])
    mask = delta.point([0] * 48 + [255] * 208)
    box = mask.getbbox()
    if not box:
        return False
    x, y, right, bottom = box
    w, h = right - x, bottom - y
    if not (1 <= w <= 4 and 7 <= h <= 60 and h >= w * 4 and y - 6 <= after[1] < bottom + 6):
        return False
    # Reject moving icons and JPEG speckles. A caret has a solid vertical core.
    return any(mask.crop((i, y, i + 1, bottom)).histogram()[255] >= h * .85 for i in range(x, right))


def strokes(text):
    if not isinstance(text, str) or not 1 <= len(text) <= 120:
        raise ValueError
    for ch in text:
        if ch in "\b\n\t":
            yield {"\b": "BACKSPACE", "\n": "ENTER", "\t": "TAB"}[ch], 0
        elif ch.isascii() and ch.isalpha():
            yield ch.upper(), 4 if ch.isupper() else 0
        elif ch in SHIFT:
            yield KEYS[SHIFT.index(ch)], 4
        elif ch in PLAIN:
            yield KEYS[PLAIN.index(ch)], 0
        else:
            raise ValueError


def coordinates(row, point, size):
    _, _, left, top, width, height, x, y, w, h = row
    u = int(left + point[0] * width / size[0])
    v = int(top + point[1] * height / size[1])
    if x <= u < x + w and y <= v < y + h:
        yield [int(u - x), int(v - y), 1]
        yield [u, v, 0]


async def focused(tree, node):
    flags = await tree.get(node, "GetState", [])
    return bool(flags and flags[0] & FOCUSED and flags[0] & EDITABLE)


async def hit(tree, frame, coords):
    node = frame
    leaf = None
    seen = set()
    for _ in range(32):
        try:
            node = await call(tree.bus, node, "GetAccessibleAtPoint", COMPONENT, "iiu", coords)
        except OSError:
            break
        if not node[0] or node[1] == "/org/a11y/atspi/null" or tuple(node) in seen:
            break
        leaf = node
        seen.add(tuple(node))
        if await focused(tree, node):
            return node
    # Qt can return the viewport inside a text editor.
    for _ in range(6):
        if not leaf or leaf == frame:
            break
        try:
            parent = await call(tree.bus, leaf, "Get", "org.freedesktop.DBus.Properties",
                                "ss", [ACCESSIBLE, "Parent"])
        except OSError:
            break
        leaf = parent.value
        if not leaf[0] or tuple(leaf) in seen:
            break
        seen.add(tuple(leaf))
        if await focused(tree, leaf):
            return leaf


async def process(bus, sender):
    try:
        return await call(bus, DBUS, "GetConnectionUnixProcessID", DBUS[0], "s", [sender])
    except OSError:
        return None


async def locate(tree, row, point, size):
    points = list(coordinates(row, point, size))
    if not points:
        return

    async def matches(app):
        return await process(tree.bus, app[0]) == row[1]

    apps = (await tree.get(ROOT, "GetChildren", []))[:128]
    for app, match in zip(apps, await asyncio.gather(*(matches(app) for app in apps))):
        if match:
            for frame in (await tree.get(app, "GetChildren", []))[:32]:
                if await tree.state(frame, ACTIVE):
                    for coords in points:
                        node = await hit(tree, frame, coords)
                        if node:
                            return node


class Editor:
    def __init__(self, host, owner, output, size, writer):
        self.host, self.owner, self.output = host, owner, output
        self.size, self.writer = size, writer
        self.row = self.node = self.tree = self.probe = None
        self.serial = 0
        self.recent = None
        self.since = 0
        self.frame = None
        self.queue = asyncio.Queue(32)

    async def listen(self, bus):
        bus.add_message_handler(self.event)
        for member, event in (("StateChanged", "object:state-changed:focused"),
                              ("TextCaretMoved", "object:text-caret-moved")):
            rule = "type='signal',interface='org.a11y.atspi.Event.Object',member='" + member + "'"
            if member == "StateChanged":
                rule += ",arg0='focused'"
            await bus.call(Message(destination=DBUS[0], path=DBUS[1], interface=DBUS[0],
                                   member="AddMatch", signature="s", body=[rule]))
            await bus.call(Message(destination=ROOT[0], path="/org/a11y/atspi/registry",
                                   interface="org.a11y.atspi.Registry", member="RegisterEvent",
                                   signature="sass", body=[event, [], ""]))

    def event(self, msg):
        if msg.message_type != MessageType.SIGNAL or msg.interface != "org.a11y.atspi.Event.Object":
            return
        node = [msg.sender, msg.path]
        if msg.member == "StateChanged" and len(msg.body) >= 2 and msg.body[0] == "focused":
            if self.node is CARET:
                self.reset()
            if not msg.body[1]:
                if self.node == node:
                    self.reset()
                if self.recent and self.recent[1] == node:
                    self.recent = None
                return
        elif msg.member != "TextCaretMoved":
            return
        now = time.monotonic()
        if self.since and now - self.since < .8:
            self.recent = now, node

    def begin(self):
        if self.probe:
            self.probe.cancel()
        if self.node is CARET:
            self.reset()
        self.since = time.monotonic()
        self.recent = None

    async def resolve(self, row, point):
        # Some Wayland clients expose focus but cannot hit-test global coordinates.
        if self.recent and next(coordinates(row, point, self.size), None):
            when, node = self.recent
            if (when >= self.since and await process(self.tree.bus, node[0]) == row[1]
                    and await focused(self.tree, node)):
                return node
        return await locate(self.tree, row, point, self.size)

    def allowed(self):
        return (self.owner in self.host.apps and self.owner in self.host.devices
                and not self.writer.is_closing())

    def report(self, show):
        if not self.writer.is_closing():
            self.writer.write(json.dumps(dict(editor=self.serial, show=show)).encode() + b"\n")

    def reset(self):
        if self.node:
            self.node = None
            self.report(False)

    def update(self, payload):
        row = json.loads(payload)
        if row != self.row:
            self.reset()
            self.row = row

    def tap(self, serial, point):
        if type(serial) is not int or not 0 < serial <= 2147483647:
            return
        if self.probe:
            self.probe.cancel()
        self.node = None
        self.serial = serial
        self.probe = asyncio.create_task(self.inspect(serial, point))

    async def blink(self, point):
        row = self.row
        if not row or not self.frame or not self.allowed():
            return
        last = None
        previous = None
        for _ in range(10):
            if self.row is not row or not self.allowed():
                return
            frame = self.frame
            if frame is not last and frame != last:
                current = await asyncio.to_thread(caret_band, frame, row, point, self.size)
                if current is None or self.row is not row:
                    return
                if caret_changed(previous, current):
                    return CARET
                previous, last = current, frame
            await asyncio.sleep(.095)

    async def inspect(self, serial, point):
        node = None
        try:
            async with asyncio.timeout(1.35):
                for delay in (.020, .040, .080, .12):
                    await asyncio.sleep(delay)
                    row = self.row
                    if row and self.tree and self.allowed():
                        try:
                            async with asyncio.timeout(.14):
                                node = await self.resolve(row, point)
                        except (OSError, TimeoutError, ValueError, TypeError):
                            continue
                        if node and row == self.row:
                            break
                        node = None
                if not node:
                    node = await self.blink(point)
        except (OSError, TimeoutError, ValueError, TypeError):
            node = None
        if self.serial != serial:
            return
        if node and self.allowed() and self.row and not self.queue.full():
            self.node = node
            self.queue.put_nowait((serial, node, []))
            self.report(True)
        else:
            self.report(False)

    def submit(self, serial, text):
        if not self.allowed():
            self.reset()
            return
        if self.node and type(serial) is int and serial == self.serial:
            try:
                self.queue.put_nowait((serial, self.node, list(strokes(text))))
            except (asyncio.QueueFull, ValueError):
                self.reset()

    async def type_keys(self):
        while True:
            serial, node, keys = await self.queue.get()

            def valid():
                return self.serial == serial and self.node is node and self.allowed()

            try:
                async with self.host.focus_lock:
                    if not valid():
                        continue
                    await asyncio.to_thread(self.host.keyboard.open)
                    for key, mods in keys:
                        if not valid():
                            break
                        async with asyncio.timeout(.25):
                            if node is not CARET and not await focused(self.tree, node):
                                if valid():
                                    self.reset()
                                break
                        await asyncio.to_thread(self.host.keyboard.press, key, mods, valid)
            except Exception:
                if valid():
                    self.reset()

    async def accessibility(self):
        buses = []
        try:
            session = await MessageBus().connect()
            buses.append(session)
            address = await call(session, ("org.a11y.Bus", "/org/a11y/bus"), "GetAddress", "org.a11y.Bus")
            bus = await MessageBus(bus_address=address).connect()
            buses.append(bus)
            self.tree = Strip(bus)
            try:
                async with asyncio.timeout(1):
                    await self.listen(bus)
            except (TimeoutError, OSError):
                pass
            await bus.wait_for_disconnect()
        except Exception:
            # Window tracking and caret detection work without the accessibility bus.
            pass
        finally:
            self.tree = None
            if self.node is not CARET:
                self.reset()
            for bus in buses:
                bus.disconnect()

    async def run(self):
        watcher = asyncio.create_task(kwin(changed=self.update, editor=self.output))
        worker = asyncio.create_task(self.type_keys())
        tasks = [watcher, worker, asyncio.create_task(self.accessibility())]
        try:
            await asyncio.wait((watcher, worker), return_when=asyncio.FIRST_COMPLETED)
        finally:
            self.row = self.frame = None
            self.reset()
            if self.probe:
                tasks.append(self.probe)
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
