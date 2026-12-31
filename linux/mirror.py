"""Share one desktop with a connected phone."""
import asyncio
import ctypes as c
from collections import deque
import io
import json
import math
import os
import secrets
import time

from PIL import Image, ImageGrab

from windows import windows, watch_focus
from desktop import BROWSER

SHORTCUTS = {"window": (56, 15), "next": (29, 109), "prev": (29, 104)}
BUTTONS = {"tap": 1, "right": 3, "up": 4, "down": 5}


def action(message, control, size, cursor=False):
    op = message.get("op")
    if op == "frame":
        return op, None
    if cursor and control and op == "release":
        return op, None
    if not control or not isinstance(op, str) or (op not in (*SHORTCUTS, *BUTTONS)
                                                and not (cursor and op in ("move", "press"))):
        raise ValueError("Control unavailable")
    if op in SHORTCUTS:
        return op, None
    point = []
    for axis, length in zip(("x", "y"), size):
        value = message.get(axis)
        if type(value) not in (int, float) or not 0 <= value <= 1:
            raise ValueError("Invalid position")
        point.append(min(length - 1, math.floor(value * length)))
    return op, point


class XScreen:
    def __init__(self, control):
        self.control = control
        self.size = None

    async def start(self):
        if self.control:
            self.x = c.CDLL("libX11.so.6")
            self.xt = c.CDLL("libXtst.so.6")
            self.x.XOpenDisplay.restype = c.c_void_p
        self.first = await asyncio.to_thread(self.capture)

    def capture(self):
        image = ImageGrab.grab(xdisplay="")
        if self.size and image.size != self.size:
            raise RuntimeError("Display changed. Reopen Mirror.")
        self.size = image.size
        image.thumbnail((1280, 800), Image.Resampling.BILINEAR)
        out = io.BytesIO()
        image.save(out, "JPEG", quality=60)
        return out.getvalue()

    async def stroke(self, keys):
        self.inject("key", None, keys)

    async def type_keys(self, strokes, check):
        display = c.c_void_p(self.x.XOpenDisplay(None))
        if not display:
            raise OSError("Display closed")
        try:
            window, revert = c.c_ulong(), c.c_int()
            self.x.XGetInputFocus(display, c.byref(window), c.byref(revert))
            initial = window.value
            for stroke in strokes:
                await asyncio.sleep(0)
                self.x.XGetInputFocus(display, c.byref(window), c.byref(revert))
                if initial < 2 or initial != window.value:
                    raise RuntimeError("Keyboard focus changed")
                check()
                for code in stroke:
                    self.xt.XTestFakeKeyEvent(display, code + 8, 1, 0)
                for code in reversed(stroke):
                    self.xt.XTestFakeKeyEvent(display, code + 8, 0, 0)
                self.x.XSync(display, 0)
        finally:
            self.x.XCloseDisplay(display)

    async def drag(self, path, check, target):
        display = c.c_void_p(self.x.XOpenDisplay(None))
        if not display:
            raise OSError("Display closed")
        held = False
        try:
            for x, y in path:
                check()
                self.xt.XTestFakeMotionEvent(display, -1, x, y, 0)
                if not held:
                    self.xt.XTestFakeButtonEvent(display, 1, 1, 0)
                    held = True
                self.x.XFlush(display)
                await asyncio.sleep(.012)
        finally:
            if held:
                self.xt.XTestFakeButtonEvent(display, 1, 0, 0)
            self.x.XCloseDisplay(display)

    def inject(self, op, point, stroke=None):
        display = c.c_void_p(self.x.XOpenDisplay(None))
        if not display:
            raise OSError("Display closed")
        try:
            if point:
                self.xt.XTestFakeMotionEvent(display, -1, *point, 0)
                if op == "move":
                    return
                event = self.xt.XTestFakeButtonEvent
                keys = [BUTTONS[op]]
            else:
                event = self.xt.XTestFakeKeyEvent
                symbols = {56: 0xffe9, 15: 0xff09, 29: 0xffe3, 104: 0xff55, 109: 0xff56}
                keys = ([code + 8 for code in stroke] if stroke else
                        [self.x.XKeysymToKeycode(display, symbols[k]) for k in SHORTCUTS[op]])
            if not all(keys):
                raise OSError("Missing key")
            for key in keys:
                event(display, key, 1, 0)
            for key in reversed(keys):
                event(display, key, 0, 0)
        finally:
            self.x.XCloseDisplay(display)

    async def next_frame(self):
        return await self.frame("frame", None)

    async def input(self, op, point):
        self.inject(op, point)

    async def frame(self, op, point):
        if op != "frame":
            self.inject(op, point)
        elif self.first:
            image, self.first = self.first, None
            return image
        self.first = None
        return await asyncio.to_thread(self.capture)

    async def close(self):
        pass


def screen(control):
    if os.getenv("WAYLAND_DISPLAY") or os.getenv("XDG_SESSION_TYPE") == "wayland":
        from portal import Portal
        return Portal(control)
    return XScreen(control)


async def browser_active():
    try:
        rows = await asyncio.wait_for(windows(), 1.5)
        return any(active and BROWSER.search(app) for _, app, _, active in rows)
    except Exception:
        return False


class Live:
    """Keep at most two frames in flight while accepting input immediately."""

    def __init__(self, source, writer, context=False):
        self.source = source
        self.writer = writer
        self.context = context and source.control
        self.browser = False
        self.slots = asyncio.BoundedSemaphore(2)
        self.open_browser = None
        self.launch = None
        self.last_launch = -10
        self.targets = {}
        self.wake = asyncio.Event()
        self.pending = deque()
        self.ready = asyncio.Event()

    def queue_touch(self, op, point):
        # Keep contact boundaries even when the compositor falls behind.
        if op == "move" and self.pending and self.pending[-1][0] == "move":
            self.pending.pop()
        if len(self.pending) >= 32:
            raise ValueError("Touch queue full")
        self.pending.append((op, point))
        self.ready.set()

    async def deliver_touch(self):
        while True:
            await self.ready.wait()
            while self.pending:
                await self.source.input(*self.pending.popleft())
            self.ready.clear()

    def focus(self, app):
        browser = bool(BROWSER.search(app))
        if self.context and self.browser != browser and not self.writer.is_closing():
            self.browser = browser
            self.writer.write(json.dumps({"tabs": browser}).encode() + b"\n")

    async def monitor(self):
        try:
            await watch_focus(self.focus)
        except Exception:
            self.focus("")
        await asyncio.Future()

    async def packet(self, kind, data):
        if not 0 < len(data) <= 2**21:
            raise ValueError("Invalid packet")
        header = json.dumps({kind: len(data)}).encode() + b"\n"
        if getattr(self.source, "window_quality", None):
            # Avoid a tiny TLS record and a second write for every frame.
            self.writer.write(header + data)
        else:
            self.writer.write(header)
            self.writer.write(data)
        await asyncio.wait_for(self.writer.drain(), 5)

    async def video(self):
        last = None
        sent = 0
        while True:
            await asyncio.wait_for(self.slots.acquire(), 10)
            start = time.monotonic()
            self.wake.clear()
            frame = await asyncio.wait_for(self.source.next_frame(), 5)
            if getattr(self.source, "video", None):
                if frame is None:
                    self.writer.write(b'{"idle":true}\n')
                    await asyncio.wait_for(self.writer.drain(), 5)
                else:
                    await self.packet("size", frame)
                continue
            if frame != last or start - sent >= 2:
                await self.packet("size", frame)
                last, sent = frame, start
            else:
                self.slots.release()
            if not isinstance(self.source, XScreen):
                continue
            delay = 1 / 30 - (time.monotonic() - start)
            if delay > 0:
                try:
                    await asyncio.wait_for(self.wake.wait(), delay)
                except TimeoutError:
                    pass

    async def switch(self, message):
        try:
            if message["op"] == "windows":
                self.targets.clear()
                rows = []
                for title, app, uid, active in await windows():
                    key = secrets.token_hex(8)
                    self.targets[key] = uid
                    rows.append([key, str(title)[:250], str(app)[:100], bool(active)])
                reply = {"rows": rows}
            else:
                uid = self.targets.pop(message.get("id"))
                self.targets.clear()
                await windows(uid)
                self.wake.set()
                return
        except Exception:
            reply = {"note": "Refresh Windows. Use Plasma 6 on Wayland or install wmctrl on X11."}
        await self.packet("windows", json.dumps(reply, ensure_ascii=False).encode())

    async def browser_window(self):
        result = await self.open_browser()
        self.writer.write(json.dumps({"phoneBrowser": result}).encode() + b"\n")
        await asyncio.wait_for(self.writer.drain(), 3)

    async def commands(self, reader, read):
        while True:
            message = await asyncio.wait_for(read(reader), 15)
            op = message.get("op")
            cursor = bool(getattr(self.source, "profile", None))
            if cursor and op == "phoneBrowser" and self.open_browser:
                if (self.launch is None or self.launch.done()) and time.monotonic() - self.last_launch > 2:
                    self.last_launch = time.monotonic()
                    self.launch = asyncio.create_task(self.browser_window())
                continue
            if cursor and op not in ("ack", "move", "press", "release", *BUTTONS):
                raise ValueError("Only pointer input is available on this display")
            if op == "ack":
                self.slots.release()
            elif self.source.control and op in ("windows", "focus"):
                await self.switch(message)
            else:
                op, point = action(message, self.source.control, self.source.size, cursor)
                if cursor and getattr(self.source, "independent", False):
                    self.queue_touch(op, point)
                    continue
                if op in ("prev", "next") and not await browser_active():
                    self.focus("")
                    continue
                if op != "frame":
                    await self.source.input(op, point)
                    self.wake.set()

    async def run(self, reader, read):
        tasks = [asyncio.create_task(self.commands(reader, read)), asyncio.create_task(self.video())]
        if getattr(self.source, "independent", False):
            tasks.append(asyncio.create_task(self.deliver_touch()))
        if self.context:
            tasks.append(asyncio.create_task(self.monitor()))
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        finally:
            if self.launch:
                tasks.append(self.launch)
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)


class Mirror:
    def __init__(self):
        self.audio_output = None
        self.window = False
        self.window_error = None
        self.owner = self.control = None
        self.task = self.main = self.approve = self.dismiss = None
        self.stopping = self.computer = self.extended = False

    def stop(self, writer=None):
        if self.task and not self.stopping and (writer is None or self.main is writer):
            self.stopping = True
            self.task.cancel()

    async def serve(self, host, digest, reader, writer, read, send, live=False, context=False,
                    grants=(), computer=False, rounds=None, thread=None, profile=None, touch=False,
                    independent=False, window=None, surface=None, video=False):
        ip = writer.get_extra_info("peername")[0]
        main = next((w for w, key in host.sessions.items() if key == digest
                     and not w.is_closing() and w.get_extra_info("peername")[0] == ip), None)
        saved = ("computer" if computer else "window" if window is not None else "mirror") in grants
        if main is None or digest not in host.devices or (not self.approve and not saved) or self.task:
            await send(writer, {"error": "Mirror unavailable or already in use"})
            return
        if profile is not None:
            from portal import Portal, PROFILES
            if (not isinstance(profile, str) or profile not in PROFILES or not live or computer
                    or type(touch) is not bool
                    or type(independent) is not bool or (independent and not touch)):
                await send(writer, {"error": "Invalid second monitor options"})
                return
            if not (os.getenv("WAYLAND_DISPLAY") or os.getenv("XDG_SESSION_TYPE") == "wayland"):
                await send(writer, {"error": "Second monitor needs Wayland. Use Mirror on X11."})
                return
            context = False
        if window is not None:
            from portal import PROFILES
            if (not isinstance(window, str) or window not in PROFILES or not live
                    or profile or computer):
                await send(writer, {"error": "Invalid window request"})
                return
        self.window = window is not None
        self.extended = profile is not None
        self.computer = computer
        self.owner = digest
        self.main, self.task = main, asyncio.current_task()
        source = None

        async def prepare():
            nonlocal source
            if computer:
                if digest not in host.agents or digest not in host.apps:
                    raise RuntimeError("Enable Agent and Apps & keyboard on Linux")
                if thread is not None:
                    from tab_screen import TabScreen
                    source = TabScreen(host, digest, thread)
                mode = True
                if not saved:
                    decision = await asyncio.wait_for(self.approve(host.devices[digest], ip, "tab" if source else True), 45)
                    if decision == "remember":
                        if (main.is_closing() or host.sessions.get(main) != digest or digest not in host.agents
                                or digest not in host.apps or self.stopping):
                            raise RuntimeError("Computer access changed")
                        host.set_approvals(digest, host.approvals.get(digest, frozenset()) | {"computer"})
                    elif decision is not True:
                        raise RuntimeError("Computer control declined")
            elif self.window:
                from portal import Portal as WindowPortal
                if not saved:
                    decision = await asyncio.wait_for(self.approve(host.devices[digest], ip, "window"), 45)
                    if decision == "remember":
                        if (main.is_closing() or host.sessions.get(main) != digest
                                or digest not in host.devices or self.stopping):
                            raise RuntimeError("Window access changed")
                        host.set_approvals(digest, host.approvals.get(digest, frozenset()) | {"window"})
                    elif decision is not True:
                        raise RuntimeError("Window sharing declined")
                self.window_error = None
                if surface:
                    from window_surface import BrowserSurface
                    source = BrowserSurface(surface)
                else:
                    source = WindowPortal(False)
                    source.window_quality = window
                source.want_video = video and window != "sharp"
                mode = False
            elif "mirror" in grants:
                mode = "control" in grants and (not self.extended or touch)
            elif self.extended:
                scope = "extend_touch" if touch else "extend"
                mode = await asyncio.wait_for(self.approve(host.devices[digest], ip, scope), 45)
                if mode is not None:
                    mode = touch and mode is True
            else:
                mode = await asyncio.wait_for(self.approve(host.devices[digest], ip), 45)
            if mode is None:
                raise RuntimeError("Sharing declined")
            if source is None:
                source = Portal(mode, profile) if self.extended else screen(mode)
            if self.extended and mode and independent:
                source.independent = True
            if not self.window and not computer and saved and "restore" in grants and hasattr(source, "remember"):
                source.remember(host, digest)
            before = None
            if self.extended:
                from display_audio import outputs
                before = await outputs()
            await asyncio.wait_for(source.start(), 65)
            if before:
                from display_audio import new_output
                self.audio_output = new_output(before, await outputs())
                if source.control and self.audio_output and not independent:
                    from display_pointer import DisplayPointer
                    source.pointer = DisplayPointer(self.audio_output)
                    if not await source.pointer.start():
                        await source.pointer.close()
                        source.pointer = None

            if self.extended and source.control and independent:
                await source.connect_panel(self.audio_output)

        setup = asyncio.create_task(prepare())
        closed = asyncio.create_task(reader.read(1))
        try:
            done, _ = await asyncio.wait((setup, closed), return_when=asyncio.FIRST_COMPLETED)
            if closed in done or main.is_closing():
                return
            setup.result()
            closed.cancel()
            await asyncio.gather(closed, return_exceptions=True)
            if computer:
                from computer import serve
                self.control = True
                rounds = rounds if type(rounds) is int and rounds in (13, 33) else None
                await send(writer, {"computer": True, "control": True, "rounds": rounds, "tabOnly": thread is not None})
                await serve(host, digest, source, reader, writer, read, send, rounds)
                return
            reply = {"control": source.control, "live": live}
            if self.window:
                reply["window"] = window
                if getattr(source, "video", None):
                    reply["video"] = "vp8"
                if surface:
                    reply["surface"] = surface
            if self.extended:
                if source.control:
                    reply["independent" if independent else "cursor"] = True
                if self.audio_output:
                    reply["displayAudio"] = True
                    reply["phoneBrowser"] = True
                reply.update(extended=True, profile=profile, width=source.size[0], height=source.size[1])
            await send(writer, reply)
            self.control = source.control
            if live:
                live_view = Live(source, writer, context)
                if self.audio_output:
                    from phone_browser import open_window
                    session, output = self.task, self.audio_output
                    live_view.open_browser = lambda: open_window(host, digest, session, output)
                await live_view.run(reader, read)
                return
            due = 0
            while not main.is_closing() and digest in host.devices:
                message = await asyncio.wait_for(read(reader), 12)
                await asyncio.sleep(max(0, due - time.monotonic()))
                due = time.monotonic() + .1
                if main.is_closing() or digest not in host.devices:
                    break
                op, point = action(message, source.control, source.size)
                if op in ("prev", "next") and not await browser_active():
                    op, point = "frame", None
                data = await asyncio.wait_for(source.frame(op, point), 8)
                if not 0 < len(data) <= 2**21:
                    raise ValueError("Invalid frame")
                await send(writer, {"size": len(data)})
                writer.write(data)
                await asyncio.wait_for(writer.drain(), 8)
        except (EOFError, ConnectionError):
            pass
        except Exception as exc:
            reason = str(exc) if isinstance(exc, RuntimeError) else "Sharing failed. Check display permissions and dependencies."
            if self.window and source is not None:
                self.window_error = "\n\n".join([reason, *source.window_log])
            await send(writer, {"error": reason[:120]})
        finally:
            self.stopping = True
            self.audio_output = None
            if self.extended and hasattr(host, "streams"):
                host.streams.end_display(self.task)
            if self.dismiss:
                self.dismiss()
            setup.cancel()
            closed.cancel()
            await asyncio.gather(setup, closed, return_exceptions=True)
            try:
                if source:
                    await source.close()
            finally:
                self.window = False
                self.owner = self.control = None
                self.task = self.main = None
                self.stopping = self.computer = self.extended = False
