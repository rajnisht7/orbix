"""Visual input confined to one managed browser page."""
import asyncio
import base64
import contextlib
import io

from PIL import Image
from desktop_actions import chord

KEYS = {
    "ENTER": ("Enter", 13), "TAB": ("Tab", 9), "ESC": ("Escape", 27),
    "SPACE": (" ", 32), "BACKSPACE": ("Backspace", 8), "DELETE": ("Delete", 46),
    "LEFT": ("ArrowLeft", 37), "UP": ("ArrowUp", 38), "RIGHT": ("ArrowRight", 39),
    "DOWN": ("ArrowDown", 40), "HOME": ("Home", 36), "END": ("End", 35),
    "PAGEUP": ("PageUp", 33), "PAGEDOWN": ("PageDown", 34),
}


def preview(data):
    raw = base64.b64decode(data, validate=True)
    with Image.open(io.BytesIO(raw)) as image:
        if image.width <= 1280 and image.height <= 800:
            return raw
        image.thumbnail((1280, 800))
        output = io.BytesIO()
        image.save(output, "JPEG", quality=80)
        return output.getvalue()


class TabScreen:
    control = True

    def __init__(self, host, owner, thread):
        self.host = host
        self.owner = owner
        self.key = owner, thread
        self.tabs = host.tasks.private_tabs.tabs
        self.tab = self.tabs.get(self.key)
        if not self.tab or not self.tab.target:
            raise RuntimeError("Private tab unavailable")
        self.target = self.tab.target
        self.session = None
        self.size = None

    def check(self):
        if (self.owner not in self.host.devices or self.owner not in self.host.apps
                or self.owner not in self.host.agents or self.tabs.get(self.key) is not self.tab
                or self.target != self.tab.target):
            raise RuntimeError("Private tab or permission changed")

    async def start(self):
        async with self.tab.lock:
            self.check()
            await self.tab.verify()
            self.check()
            reply = await self.tab.call("Target.attachToTarget", targetId=self.target, flatten=True)
            self.session = reply["sessionId"]

    async def close(self):
        if self.session:
            with contextlib.suppress(Exception):
                async with asyncio.timeout(2), self.tab.lock:
                    await self.tab.call("Target.detachFromTarget", sessionId=self.session)
        self.session = None

    async def send(self, method, **params):
        self.check()
        if not self.session:
            raise RuntimeError("Private session ended")
        return await self.tab.call(method, self.session, **params)

    async def identity(self):
        frame = (await self.send("Page.getFrameTree"))["frameTree"]["frame"]
        return self.target, frame["loaderId"], frame.get("url")

    async def focus(self):
        async with self.tab.lock:
            return await self.identity()

    async def frame(self, op, point):
        async with self.tab.lock:
            metrics = await self.send("Page.getLayoutMetrics")
            viewport = metrics["cssVisualViewport"]
            self.size = viewport["clientWidth"], viewport["clientHeight"]
            capture = await self.send("Page.captureScreenshot", format="jpeg", quality=75,
                                      captureBeyondViewport=False)
            self.check()
        return await asyncio.to_thread(preview, capture["data"])

    async def drag(self, path, check, target):
        async with self.tab.lock:
            if target != await self.identity():
                raise RuntimeError("Private page changed before drag")
            x, y = path[0]
            check()
            try:
                await self.send("Input.dispatchMouseEvent", type="mousePressed", x=x, y=y,
                                button="left", buttons=1, clickCount=1)
                for x, y in path[1:]:
                    check()
                    await self.send("Input.dispatchMouseEvent", type="mouseMoved", x=x, y=y,
                                    button="left", buttons=1)
                    await asyncio.sleep(.012)
            finally:
                await self.send("Input.dispatchMouseEvent", type="mouseReleased", x=x, y=y,
                                button="left", clickCount=1)

    async def apply(self, target, op, point, value):
        async with self.tab.lock:
            if target != await self.identity():
                raise RuntimeError("Private page changed before input")
            if op == "type":
                await self.send("Input.insertText", text=value)
            elif op == "key":
                key, flags = chord(value)
                if flags & 10 or flags & 1 and key != "A":
                    raise RuntimeError("Use in-page keys only")
                if key not in KEYS and not (len(key) == 1 and key.isalnum()):
                    raise RuntimeError("Unsupported page key")
                name, code = KEYS[key] if key in KEYS else (key if flags & 4 else key.lower(), ord(key))
                for event in ("keyDown", "keyUp"):
                    await self.send("Input.dispatchKeyEvent", type=event, key=name,
                                    windowsVirtualKeyCode=code, modifiers=(flags & 5) << 1)
            elif op in ("up", "down"):
                await self.send("Input.dispatchMouseEvent", type="mouseWheel", x=point[0], y=point[1],
                                deltaX=0, deltaY=420 if op == "down" else -420)
            elif op == "move":
                await self.send("Input.dispatchMouseEvent", type="mouseMoved", x=point[0], y=point[1])
            elif op in ("tap", "right"):
                for event in ("mousePressed", "mouseReleased"):
                    await self.send("Input.dispatchMouseEvent", type=event, x=point[0], y=point[1],
                                    button="left" if op == "tap" else "right", clickCount=1)
            else:
                raise ValueError("Invalid page input")
