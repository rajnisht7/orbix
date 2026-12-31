"""Wayland capture through the desktop sharing picker."""
import asyncio
import contextlib
import os
import secrets
import shutil
import sys

from dbus_next import Message, MessageType, Variant
from dbus_next.aio import MessageBus

from mirror import SHORTCUTS
import window_video

DEST = "org.freedesktop.portal.Desktop"
ROOT = "/org/freedesktop/portal/desktop"
CAST = "org.freedesktop.portal.ScreenCast"
REMOTE = "org.freedesktop.portal.RemoteDesktop"
REQUEST = "org.freedesktop.portal.Request"
SESSION = "org.freedesktop.portal.Session"


def token():
    return "orbix" + secrets.token_hex(10)


WINDOW = 2
VIRTUAL = 4
EMBEDDED = 2
POINTER = 2
TOUCHSCREEN = 4
PROFILES = {
    # Long edge, short edge, frame limit and JPEG quality.
    "smooth": (1280, 800, 60, 72),
    "sharp": (1920, 1200, 30, 86),
    "light": (960, 600, 60, 60),
}


def encoding(size, profile):
    width, height = size
    wide, short, rate, quality = PROFILES[profile]
    if width < height:
        wide, short = short, wide
    scale = min(wide / width, short / height, 1)
    w, h = (max(2, int(n * scale / 2) * 2) for n in size)
    return w, h, rate, quality


WINDOW_POLICY = ("stream-properties=props,node.dont-reconnect=(boolean)true,"
                 "node.dont-move=(boolean)true,node.dont-fallback=(boolean)true,"
                 "node.follow-default-target=(boolean)false")
WINDOW_RETRY_DELAY = .18
WINDOW_FIRST_FRAME = 5
WINDOW_ERRORS = {
    "missing": "Live Window needs GStreamer pipewiresrc and jpegenc. Check gst-plugin-pipewire and gst-plugins-good.",
    "permission": "PipeWire denied window access. Check the desktop portal and share again.",
    "format": "Unsupported window format. Open Live Window details in Orbix on Linux.",
    "scale": "Window scaling failed. Open Live Window details in Orbix on Linux.",
    "caps": "Missing capssetter. Install gst-plugins-good (Arch) or gstreamer1.0-plugins-good (Debian).",
    "gl_missing": "Missing GStreamer OpenGL. Install gst-plugins-base-libs (Arch) or gstreamer1.0-gl (Debian).",
    "gl_context": "Cannot open EGL for window capture. Check Linux graphics drivers and session access.",
    "timeout": "No frame from PipeWire. Keep the window visible and check the desktop portal.",
    "large": "Window frame exceeds 2 MiB. Choose Light or resize the window.",
    "invalid": "GStreamer returned an invalid JPEG frame. Check the JPEG plugin.",
    "node": "PipeWire lost the selected window. Reopen it and select it again.",
    "exit": "Window capture exited. Open Live Window details in Orbix on Linux.",
}


def window_failure(diagnostic):
    detail = diagnostic.lower()
    for code, matches in (
        ("missing", (b'no element "pipewiresrc"', b'no element "jpegenc"')),
        ("permission", (b"permission denied", b"access denied", b"not permitted")),
        ("caps", (b'no element "capssetter"',)),
        ("scale", (b"output scaled size - integer overflow",)),
        ("gl_missing", (b'no element "glupload"', b'no element "glcolorconvert"', b'no element "gldownload"')),
        ("gl_context", (b"egl_not_initialized", b"failed to initialize egl", b"failed to create context",
                        b"cannot create egl", b"failed to create gl context", b"could not initialize window")),
        ("format", (b"negotiat", b"format", b"could not link", b"caps", b"dmabuf", b"dma-buf")),
        ("node", (b"failed to connect", b"no such node", b"unknown node", b"target not found", b"no such file")),
    ):
        if any(word in detail for word in matches):
            return code
    return "exit"


# Desktop pixels are square. Correct the metadata before the scaler computes a size.
SQUARE_PIXELS = ("!", "capssetter", "caps=video/x-raw,pixel-aspect-ratio=(fraction)1/1")


# Scale and encode on separate threads without building a backlog.
LATEST = ("!", "queue", "leaky=downstream", "max-size-buffers=1", "max-size-bytes=0", "max-size-time=0")


def compatibility_filters(info, profile, large):
    # Some sources cannot negotiate a pooled buffer with the combined scaler.
    if large:
        profile = "light"
    size = getattr(info.get("size"), "value", None)
    if (isinstance(size, (tuple, list)) and len(size) == 2
            and all(type(n) is int and 2 <= n <= 16384 for n in size)):
        width, height, _, quality = encoding(size, profile)
    else:
        limit, _, _, quality = PROFILES[profile]
        width = height = f"[2,{limit}]"
    return ["use-bufferpool=false", "!", "video/x-raw", *LATEST,
            *SQUARE_PIXELS, "!", "videoconvert", "!", "videoscale", "add-borders=true",
            "!", f"video/x-raw,format=I420,width={width},height={height},pixel-aspect-ratio=1/1",
            *LATEST, "!", "jpegenc", f"quality={quality}", "!", "fdsink", "fd=1", "sync=false"]


def gl_filters(profile):
    # Let glupload negotiate DMA-BUF modifiers with EGL before requesting CPU pixels.
    limit, _, _, quality = PROFILES[profile]
    return [*LATEST,
            "!", "glupload", "!", "glcolorconvert", "!", "video/x-raw(memory:GLMemory),format=RGBA",
            "!", "gldownload", "!", "video/x-raw,format=RGBA",
            *SQUARE_PIXELS, "!", "videoconvertscale", "n-threads=2", "add-borders=true",
            "!", f"video/x-raw,format=I420,width=[2,{limit}],height=[2,{limit}],pixel-aspect-ratio=1/1",
            *LATEST, "!", "jpegenc", f"quality={quality}", "!", "fdsink", "fd=1", "sync=false"]


def window_stream(streams, quality):
    if len(streams) != 1 or quality not in PROFILES:
        raise RuntimeError("Pick exactly one window")
    node, info = streams[0]
    if (type(node) is not int or not 0 < node < 0xffffffff
            or not isinstance(info, dict) or "mapping_id" in info
            or getattr(info.get("source_type"), "value", None) != WINDOW):
        raise RuntimeError("The portal did not confirm a window. No screen shared.")
    # Negotiate fresh caps when the window is resized.
    limit, _, _, jpeg = PROFILES[quality]
    filters = video_filters(f"[2,{limit}]", f"[2,{limit}]", jpeg, borders=True, window=True)
    return node, filters


def virtual_stream(streams):
    if len(streams) != 1:
        raise RuntimeError("Choose exactly one virtual display")
    node, info = streams[0]
    if type(node) is not int or not 0 < node < 0xffffffff:
        raise RuntimeError("Invalid virtual display stream")
    if "source_type" not in info or info["source_type"].value != VIRTUAL:
        raise RuntimeError("The portal did not confirm a virtual display. No screen shared.")
    size = info["size"].value if "size" in info else ()
    if not isinstance(size, (list, tuple)) or len(size) != 2 or not all(type(n) is int and 2 <= n <= 16384 for n in size):
        raise RuntimeError("Invalid virtual display dimensions")
    return node, size


def video_filters(width, height, quality, borders=False, window=False):
    normalize = ("!", "video/x-raw", *SQUARE_PIXELS) if window else ()
    encoder_queue = LATEST if window else ()
    return [*LATEST,
            *normalize, "!", "videoconvertscale", "n-threads=2", "add-borders=true" if borders else "add-borders=false",
            "!", f"video/x-raw,format=I420,width={width},height={height},pixel-aspect-ratio=1/1",
            *encoder_queue, "!", "jpegenc", f"quality={quality}", "!", "fdsink", "fd=1", "sync=false"]


class Portal:
    def __init__(self, control, profile=None):
        self.profile = profile
        self.window_quality = self.failure = self.errors = None
        self.window_log = []
        self.diagnostic = b""
        self.independent = False
        self.restore_path = None
        self.capabilities = {}
        self.panel = self.mapping = None
        self.held = False
        self.rate = 0
        self.next_send = 0
        self.control = control
        self.bus = self.session = self.process = self.pump = None
        self.ready = self.frame_ready = asyncio.Event()
        self.want_video = False
        self.video = None
        self.latest = None
        self.pointer = None
        self.closed = False

    def remember(self, host, key):
        if not self.profile:
            scope = "mirror-input" if self.control else "mirror-view"
        elif not self.control:
            scope = "extend-view"
        else:
            scope = "extend-touch" if self.independent else "extend-pointer"
        self.restore_path = host.share_path(key, scope)

    async def properties(self, interface):
        if interface not in self.capabilities:
            reply = await self.call("org.freedesktop.DBus.Properties", "GetAll", "s", [interface])
            self.capabilities[interface] = reply.body[0]
        return self.capabilities[interface]

    async def persistence(self, interface):
        path = self.restore_path
        if path is None:
            return {}
        try:
            caps = await self.properties(interface)
            minimum = 2 if interface == REMOTE else 4
            if getattr(caps.get("version"), "value", 0) < minimum:
                return {}
            options = {"persist_mode": Variant("u", 2)}
            if path.exists():
                with path.open("rb") as saved:
                    raw = saved.read(4097)
                path.unlink()
                if raw and len(raw) <= 4096 and b"\0" not in raw:
                    options["restore_token"] = Variant("s", raw.decode())
            return options
        except (OSError, UnicodeError, RuntimeError, TimeoutError):
            return {}

    def save_restore(self, values):
        value = getattr(values.get("restore_token"), "value", None)
        if isinstance(value, str) and value and len(value.encode()) <= 4096:
            with contextlib.suppress(OSError):
                with self.restore_path.open("x") as out:
                    os.fchmod(out.fileno(), 0o600)
                    out.write(value)

    async def call(self, interface, member, signature="", body=None, path=ROOT):
        result = await asyncio.wait_for(self.bus.call(Message(
            destination=DEST, path=path, interface=interface, member=member,
            signature=signature, body=body or [])), 8)
        if result.message_type == MessageType.ERROR:
            raise RuntimeError("Desktop sharing unavailable. Check the Wayland portal.")
        return result

    async def request(self, interface, member, args, options):
        handle = token()
        options["handle_token"] = Variant("s", handle)
        path = ROOT + "/request/" + self.bus.unique_name[1:].replace(".", "_") + "/" + handle
        response = asyncio.get_running_loop().create_future()

        def receive(msg):
            if (msg.message_type == MessageType.SIGNAL and msg.interface == REQUEST
                    and msg.member == "Response" and msg.path == path and not response.done()):
                response.set_result(msg.body)

        self.bus.add_message_handler(receive)
        try:
            signature = ("os" if len(args) == 2 else "o" if args else "") + "a{sv}"
            result = await self.call(interface, member, signature, [*args, options])
            path = result.body[0]
            status, values = await response
            if status:
                raise RuntimeError("Desktop sharing cancelled or denied")
            return values
        finally:
            self.bus.remove_message_handler(receive)
            if not response.done() or response.cancelled():
                with contextlib.suppress(Exception):
                    await self.call(REQUEST, "Close", path=path)

    def signal(self, msg):
        if (msg.message_type == MessageType.SIGNAL and msg.interface == SESSION
                and msg.path == self.session and msg.member == "Closed"):
            self.closed = True
            self.frame_ready.set()

    async def start(self):
        if not shutil.which("gst-launch-1.0"):
            raise RuntimeError("Install GStreamer with PipeWire and JPEG support")
        self.bus = await MessageBus(negotiate_unix_fd=True).connect()
        self.bus.add_message_handler(self.signal)
        match = f"type='signal',sender='{DEST}',path_namespace='{ROOT}'"
        result = await self.bus.call(Message(destination="org.freedesktop.DBus",
            path="/org/freedesktop/DBus", interface="org.freedesktop.DBus",
            member="AddMatch", signature="s", body=[match]))
        if result.message_type == MessageType.ERROR:
            raise RuntimeError("Cannot listen to the desktop portal")
        if self.window_quality:
            available = await self.properties(CAST)
            if self.control or not getattr(available.get("AvailableSourceTypes"), "value", 0) & WINDOW:
                raise RuntimeError("Window sharing requires a compatible desktop portal")
        if self.profile:
            available = await self.properties(CAST)
            if not getattr(available.get("AvailableSourceTypes"), "value", 0) & VIRTUAL:
                raise RuntimeError("No virtual display support. Use a Wayland session with a compatible ScreenCast portal.")
            if not getattr(available.get("AvailableCursorModes"), "value", 0) & EMBEDDED:
                raise RuntimeError("The portal cannot include the desktop pointer in the second monitor.")
        interface = REMOTE if self.control else CAST
        values = await self.request(interface, "CreateSession", [], {"session_handle_token": Variant("s", token())})
        self.session = values["session_handle"].value
        devices = POINTER if self.profile else 3
        if self.independent:
            devices = TOUCHSCREEN
            caps = await self.properties(REMOTE)
            if not getattr(caps.get("AvailableDeviceTypes"), "value", 0) & devices:
                raise RuntimeError("No touchscreen portal. Turn off independent touch to use the shared mouse.")
        persistence = await self.persistence(interface)
        options = {"types": Variant("u", VIRTUAL if self.profile else 1)}
        if self.window_quality:
            options.update(types=Variant("u", WINDOW), multiple=Variant("b", False))
        if self.control:
            await self.request(REMOTE, "SelectDevices", [self.session], {"types": Variant("u", devices), **persistence})
        else:
            options.update(persistence)
        if self.profile:
            options.update(cursor_mode=Variant("u", EMBEDDED), multiple=Variant("b", False))
        await self.request(CAST, "SelectSources", [self.session], options)
        values = await self.request(interface, "Start", [self.session, ""], {})
        if self.control and getattr(values.get("devices"), "value", 0) & devices != devices:
            raise RuntimeError("Input access not granted. Try view only.")
        streams = values["streams"].value
        if self.window_quality:
            self.node, filters = window_stream(streams, self.window_quality)
            self.rate = PROFILES[self.window_quality][2]
            self.size = (0, 0)
            await self.open_window(streams[0][1], filters)
            return
        elif self.profile:
            self.node, self.size = virtual_stream(streams)
            self.mapping = getattr(streams[0][1].get("mapping_id"), "value", None)
            width, height, self.rate, quality = encoding(self.size, self.profile)
            filters = video_filters(width, height, quality)
        else:
            self.node, info = streams[0]
            if "size" not in info:
                raise RuntimeError("The portal did not provide display dimensions")
            self.size = info["size"].value
            width, height = self.size
            scale = min(1280 / width, 800 / height, 1)
            width, height = (max(2, int(n * scale / 2) * 2) for n in self.size)
            filters = ["!", "queue", "leaky=downstream", "max-size-buffers=1",
                       "!", "videorate", "drop-only=true", "max-rate=30",
                       "!", "videoconvert", "!", "videoscale", "!",
                       f"video/x-raw,format=I420,width={width},height={height}",
                       "!", "jpegenc", "quality=60", "!", "fdsink", "fd=1", "sync=false"]
        if persistence:
            self.save_restore(values)
        result = await self.call(CAST, "OpenPipeWireRemote", "oa{sv}", [self.session, {}])
        fd = result.unix_fds[result.body[0]]
        try:
            self.process = await asyncio.create_subprocess_exec(
                "gst-launch-1.0", "-q", "pipewiresrc", f"fd={fd}", f"path={self.node}", *filters,
                pass_fds=(fd,), stdout=asyncio.subprocess.PIPE, limit=2**21)
        finally:
            os.close(fd)
        self.pump = asyncio.create_task(self.frames())
        await self.frame_ready.wait()
        self.check()

    async def open_window(self, info, filters):
        target = f"path={self.node}"
        if "pipewire-serial" in info:
            serial = info["pipewire-serial"].value
            if type(serial) is not int or not 0 < serial < 2**64:
                raise RuntimeError("Invalid window serial. Select the window again.")
            target = f"target-object={serial}"

        # Try video on this exact window, then use JPEG if negotiation fails.
        modes = ("direct", "compatibility", "egl")
        attempts = [(False, mode) for mode in modes]
        if self.want_video:
            attempts = [(True, mode) for mode in modes] + attempts
        skip_video = False
        for video, mode in attempts:
            if video and skip_video:
                continue
            if mode == "egl" and self.failure != "format":
                continue
            if self.process:
                await self.stop_capture()
                if not video and not self.video and self.failure != "format":
                    await asyncio.sleep(WINDOW_RETRY_DELAY)
            pipeline = filters
            if mode == "egl":
                pipeline = gl_filters(self.window_quality)
            elif mode == "compatibility":
                pipeline = compatibility_filters(info, self.window_quality, self.failure == "large")
            self.video = window_video.VideoSlot() if video else None
            if video:
                pipeline = window_video.encoder(pipeline, self.window_quality)
            env = dict(os.environ, LC_ALL="C", GST_DEBUG_NO_COLOR="1")
            if mode == "egl":
                env["GST_GL_PLATFORM"] = "egl"
            self.check_session()
            self.frame_ready.clear()
            self.failure = self.latest = None
            self.diagnostic = b""
            remote = await self.call(CAST, "OpenPipeWireRemote", "oa{sv}", [self.session, {}])
            fd = remote.unix_fds[remote.body[0]]
            try:
                self.check_session()
                self.process = await asyncio.create_subprocess_exec(
                    "gst-launch-1.0", "-q", "pipewiresrc", f"fd={fd}", target, WINDOW_POLICY, *pipeline,
                    pass_fds=(fd,), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                    env=env, limit=4096 if self.video else 2**21)
            finally:
                os.close(fd)
            self.errors = asyncio.create_task(self.read_errors())
            self.pump = asyncio.create_task(self.frames())
            try:
                await asyncio.wait_for(self.frame_ready.wait(), WINDOW_FIRST_FRAME)
            except TimeoutError:
                self.failure = "timeout"
            self.check_session()
            if not self.failure:
                return
            if os.getenv("ORBIX_WINDOW_DEBUG") == "1" and sys.stderr:
                print(f"Live Window ({mode}): {self.failure}", file=sys.stderr)
            self.window_log.append(self.capture_details("vp8 " + mode if video else mode))
            if video and (self.failure != "format" or b"no element" in self.diagnostic.lower()):
                skip_video = True
            if self.failure in ("missing", "permission", "caps"):
                break
        raise RuntimeError(WINDOW_ERRORS[self.failure])

    def capture_details(self, mode):
        text = self.diagnostic[-2048:].decode(errors="replace")
        text = "".join(c for c in text if c.isprintable() or c == "\n").strip()
        return f"{mode} ({self.failure})\n{text}".strip()

    async def read_errors(self):
        while chunk := await self.process.stderr.read(4096):
            self.diagnostic = (self.diagnostic + chunk)[-8192:]
            if os.getenv("ORBIX_WINDOW_DEBUG") == "1" and sys.stderr:
                with contextlib.suppress(OSError, UnicodeError):
                    sys.stderr.write(chunk.decode(errors="replace"))

    def check_session(self):
        if self.closed or not self.bus.connected:
            raise RuntimeError("Desktop closed the window share. Reopen the window and select it again.")

    async def stop_capture(self):
        tasks = [task for task in (self.pump, self.errors) if task]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self.pump = self.errors = None
        if self.process:
            with contextlib.suppress(ProcessLookupError):
                self.process.kill()
            await self.process.communicate()
            self.process = None

    async def frames(self):
        try:
            if self.video:
                first = True
                while True:
                    frame = await window_video.read_frame(self.process.stdout)
                    window_video.validate(frame, PROFILES[self.window_quality][0], first)
                    first = False
                    await self.video.offer(self, frame)
            while True:
                frame = await self.process.stdout.readuntil(b"\xff\xd9")
                if self.window_quality and (len(frame) > 2**21 or not frame.startswith(b"\xff\xd8")):
                    self.failure = "large" if len(frame) > 2**21 else "invalid"
                    self.frame_ready.set()
                    return
                self.latest = frame
                self.frame_ready.set()
        except (asyncio.IncompleteReadError, asyncio.LimitOverrunError) as error:
            if self.window_quality:
                if isinstance(error, asyncio.LimitOverrunError):
                    self.failure = "large"
                else:
                    # stderr may trail the last bytes on stdout.
                    if self.errors:
                        await asyncio.wait([self.errors], timeout=.15)
                    self.failure = window_failure(self.diagnostic)
            else:
                self.closed = True
            self.frame_ready.set()
        except ValueError:
            self.failure = "format"
            self.frame_ready.set()

    def check(self):
        if self.window_quality:
            self.check_session()
            if self.failure:
                self.window_log.append(self.capture_details("stream"))
                raise RuntimeError(WINDOW_ERRORS[self.failure])
            return
        if self.closed or not self.bus.connected:
            raise RuntimeError("Screen stream ended. Check PipeWire and GStreamer.")

    async def notify(self, kind, signature, *args):
        await self.call(REMOTE, "Notify" + kind, "oa{sv}" + signature, [self.session, {}, *args])

    async def connect_panel(self, output):
        from panel_input import PanelInput, UNAVAILABLE
        if not self.independent or not self.control or not self.profile:
            raise RuntimeError(UNAVAILABLE)
        if self.mapping and output and self.mapping != output:
            raise RuntimeError(UNAVAILABLE)
        name = self.mapping or output
        if not isinstance(name, str) or not name or "\x00" in name:
            raise RuntimeError(UNAVAILABLE)
        self.panel = PanelInput(name, self.size)
        response = await self.call(REMOTE, "ConnectToEIS", "oa{sv}", [self.session, {}])
        await self.panel.connect(response.unix_fds[response.body[0]])

    async def release(self):
        if self.held:
            if self.independent:
                await self.panel.send("release", None)
            else:
                await self.notify("PointerButton", "iu", 272, 0)
            self.held = False

    async def input(self, op, point):
        self.check()
        if op == "release":
            await self.release()
            return
        if self.independent:
            if not self.control or not self.profile or op not in ("press", "move") or not point:
                raise ValueError("Invalid touchscreen input")
            if self.held != (op == "move"):
                raise ValueError("Invalid contact sequence")
            await self.panel.send(op, point)
            self.held = True
            return
        if self.held and op != "move":
            await self.release()
        if point:
            if self.pointer:
                await self.pointer.move(self.notify, self.node, point, self.size)
            else:
                await self.notify("PointerMotionAbsolute", "udd", self.node, *map(float, point))
            if op == "press":
                self.held = True
                await self.notify("PointerButton", "iu", 272, 1)
                return
            if op == "move":
                self.check()
                return
            if op in ("up", "down"):
                await self.notify("PointerAxisDiscrete", "ui", 0, -1 if op == "up" else 1)
            else:
                await self.press("PointerButton", [272 if op == "tap" else 273])
        elif op in SHORTCUTS:
            await self.press("KeyboardKeycode", SHORTCUTS[op])
        self.check()

    async def drag(self, path, check, target):
        held = False
        try:
            for point in path:
                check()
                await self.notify("PointerMotionAbsolute", "udd", self.node, *map(float, point))
                if not held:
                    check()
                    held = True
                    await self.notify("PointerButton", "iu", 272, 1)
                await asyncio.sleep(.012)
        finally:
            if held:
                await self.notify("PointerButton", "iu", 272, 0)

    async def stroke(self, keys):
        self.check()
        await self.press("KeyboardKeycode", keys)

    async def next_frame(self):
        if self.video:
            return await self.video.take(self)
        try:
            await asyncio.wait_for(self.frame_ready.wait(), 1.5)
        except TimeoutError:
            pass
        if self.rate:
            # Sample the newest frame after pacing, including the last change before idle.
            clock = asyncio.get_running_loop().time
            delay = self.next_send - clock()
            if delay > 0:
                await asyncio.sleep(delay)
            period = 1 / self.rate
            self.next_send = max(self.next_send + period, clock() + period * .75)
        self.frame_ready.clear()
        self.check()
        return self.latest

    async def frame(self, op, point):
        await self.input(op, point)
        return self.latest

    async def press(self, kind, keys):
        held = []
        try:
            for key in keys:
                held.append(key)
                await self.notify(kind, "iu", key, 1)
        finally:
            for key in reversed(held):
                with contextlib.suppress(Exception):
                    await self.notify(kind, "iu", key, 0)

    async def close(self):
        if self.panel:
            self.panel.close()
            self.panel = None
            self.held = False
        with contextlib.suppress(Exception):
            await self.release()
        if self.pointer:
            await self.pointer.close()
            self.pointer = None
        try:
            await self.stop_capture()
        finally:
            if self.bus:
                try:
                    if self.session and self.bus.connected:
                        with contextlib.suppress(Exception):
                            await self.call(SESSION, "Close", path=self.session)
                finally:
                    self.bus.disconnect()
