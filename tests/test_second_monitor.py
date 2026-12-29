"""Virtual display negotiation, geometry, input and session boundaries."""
import asyncio
import os
import random
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, Mock, patch

from dbus_next import MessageType, Variant

import mirror
import portal


class DisplayMatrix(TestCase):
    def test_scaling_and_pointer_edges(self):
        rng = random.Random(461)
        for name, (large, small, fps, quality) in portal.PROFILES.items():
            for _ in range(2048):
                size = [rng.randrange(240, 8193), rng.randrange(240, 8193)]
                w, h, rate, q = portal.encoding(size, name)
                self.assertEqual((rate, q), (fps, quality))
                self.assertTrue(2 <= max(w, h) <= large and 2 <= min(w, h) <= small)
                self.assertEqual((w | h) % 2, 0)
                self.assertLessEqual(w, size[0])
                self.assertLessEqual(h, size[1])
                self.assertLess(abs(w * size[1] - h * size[0]), 2 * max(size))
                x, y = rng.randrange(w), rng.randrange(h)
                msg = dict(op=rng.choice(tuple(mirror.BUTTONS)), x=x / w, y=y / h)
                _, point = mirror.action(msg, True, size)
                self.assertLessEqual(abs(point[0] - x * size[0] // w), 1)
                self.assertLessEqual(abs(point[1] - y * size[1] // h), 1)
                with self.assertRaises(ValueError):
                    mirror.action(msg, False, size)
                with self.assertRaises(ValueError):
                    mirror.action(dict(msg, x=rng.choice([-1, 1.1, True, float("nan")])), True, size)

    def test_stream_identity(self):
        good = {"source_type": Variant("u", 4), "size": Variant("(ii)", [1920, 1080])}
        self.assertEqual(portal.virtual_stream([[42, good]]), (42, [1920, 1080]))
        for node in (-1, True, 0, 0xffffffff):
            with self.assertRaises(RuntimeError):
                portal.virtual_stream([[node, good]])
        for streams in ([], [[1, good], [2, good]], [[1, {}]], [[1, {"source_type": Variant("u", 4)}]]):
            with self.assertRaises(RuntimeError):
                portal.virtual_stream(streams)
        for i in range(2048):
            bad = dict(good, source_type=Variant("u", i if i != 4 else 5))
            with self.assertRaises(RuntimeError):
                portal.virtual_stream([[i, bad]])
            bad = dict(good, size=Variant("(ii)", [1920, -i]))
            with self.assertRaises(RuntimeError):
                portal.virtual_stream([[i, bad]])


class Session(IsolatedAsyncioTestCase):
    async def test_portal(self):
        for touch in (False, True):
            for fault in (None, "physical", "cursor", "virtual", "cancel", "pointer"):
                if not touch and fault == "pointer":
                    continue
                with self.subTest(touch=touch, fault=fault):
                    await self.negotiate(touch, fault)

    async def test_touchscreen_negotiation(self):
        for fault in (None, "physical", "missing", "cancel", "pointer"):
            await self.negotiate(True, fault, True)

    async def negotiate(self, touch, fault, independent=False):
        source = portal.Portal(touch, "smooth")
        source.independent = independent
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        source.restore_path = Path(directory.name) / "grant"
        source.restore_path.write_text("previous")
        device = 4 if independent else 2
        bus = Mock(unique_name=":1.7", connected=True)
        bus.connect = AsyncMock(return_value=bus)
        granted = (2 if independent else 1) if fault == "pointer" else device
        proc = Mock(stdout=asyncio.StreamReader(), communicate=AsyncMock())
        proc.stdout.feed_data(b"one\xff\xd9two\xff\xd9")
        calls = []

        async def respond(msg):
            msg._marshall(negotiate_unix_fd=True)
            calls.append(msg.member)
            reply = SimpleNamespace(message_type=MessageType.METHOD_RETURN, body=[])
            if msg.member == "GetAll":
                reply.body = [{"version": Variant("u", 4), "AvailableDeviceTypes": Variant("u", 2 if fault == "missing" else 7),
                               "AvailableSourceTypes": Variant("u", 3 if fault == "virtual" else 7),
                               "AvailableCursorModes": Variant("u", 1 if fault == "cursor" else 3)}]
            if msg.member == "OpenPipeWireRemote":
                reply.body = [0]
                reply.unix_fds = [os.open(os.devnull, os.O_RDONLY)]
            if msg.member in ("CreateSession", "SelectDevices", "SelectSources", "Start"):
                options = msg.body[-1]
                if msg.member == ("SelectDevices" if touch else "SelectSources"):
                    self.assertEqual(options["restore_token"].value, "previous")
                    self.assertEqual(options["persist_mode"].value, 2)
                else:
                    self.assertNotIn("restore_token", options)
                    self.assertNotIn("persist_mode", options)
                if msg.member == "SelectSources":
                    self.assertEqual(options["types"].value, 4)
                    self.assertEqual(options["cursor_mode"].value, 2)
                    self.assertFalse(options["multiple"].value)
                if msg.member == "SelectDevices":
                    self.assertEqual(options["types"].value, device)
                if msg.member == "Start":
                    self.assertEqual(msg.interface, portal.REMOTE if touch else portal.CAST)
                path = portal.ROOT + "/request/1_7/" + options["handle_token"].value
                reply.body = [path]
                info = {"size": Variant("(ii)", [1920, 1080]),
                        "source_type": Variant("u", 1 if fault == "physical" else 4)}
                values = {"restore_token": Variant("s", "next"),
                          "session_handle": Variant("s", "/session"),
                          "devices": Variant("u", granted),
                          "streams": Variant("a(ua{sv})", [[55, info]])}
                handler = bus.add_message_handler.call_args.args[0]
                handler(SimpleNamespace(path=path, interface=portal.REQUEST, member="Response",
                                        message_type=MessageType.SIGNAL,
                                        body=[int(msg.member == "Start" and fault == "cancel"), values]))
            return reply

        bus.call = respond
        with patch("portal.MessageBus", return_value=bus), patch("portal.shutil.which", return_value="gst"), \
                patch("portal.asyncio.create_subprocess_exec", return_value=proc) as start:
            try:
                if fault:
                    with self.assertRaises(RuntimeError):
                        await asyncio.wait_for(source.start(), 2)
                    self.assertNotIn("OpenPipeWireRemote", calls)
                    start.assert_not_called()
                else:
                    await asyncio.wait_for(source.start(), 2)
                    self.assertEqual(source.restore_path.read_text(), "next")
                    self.assertEqual("SelectDevices" in calls, touch)
                    self.assertIn("path=55", start.call_args.args)
                    self.assertIn("max-size-buffers=1", start.call_args.args)
                    self.assertEqual(await source.next_frame(), b"two\xff\xd9")
                    proc.stdout.feed_data(b"three\xff\xd9four\xff\xd9")
                    self.assertEqual(await source.next_frame(), b"four\xff\xd9")
                    proc.stdout.feed_eof()
                    with self.assertRaises(RuntimeError):
                        await source.next_frame()
            finally:
                await source.close()
            self.assertEqual("Close" in calls, "CreateSession" in calls)
            bus.disconnect.assert_called_once()

    async def test_session_boundaries(self):
        for case in ("no main", "busy", "x11", "bad touch", "unknown", "deny", "view", "input", "saved", "read only"):
            with self.subTest(case=case):
                sharing = mirror.Mirror()
                writer = Mock()
                writer.get_extra_info.return_value = ("127.0.0.1", 1)
                writer.is_closing.return_value = False
                host = SimpleNamespace(sessions={} if case == "no main" else {writer: "key"}, devices={"key": "Phone"})
                sharing.approve = AsyncMock(return_value=None if case == "deny" else True)
                if case == "busy":
                    sharing.task = object()
                send = AsyncMock()
                grants = ("mirror", "control") if case == "saved" else ("mirror",) if case == "read only" else ()
                profile = "other" if case == "unknown" else "light"
                touch = "yes" if case == "bad touch" else case not in ("view", "saved")

                async def start(source):
                    source.size = [800, 600]

                with patch.dict(os.environ, WAYLAND_DISPLAY="", XDG_SESSION_TYPE="x11" if case == "x11" else "wayland"), \
                        patch.object(portal.Portal, "start", start), patch.object(mirror.Live, "run") as run, \
                        patch("mirror.screen") as fallback:
                    await sharing.serve(host, "key", asyncio.StreamReader(), writer, None, send, live=True,
                                        profile=profile, touch=touch, grants=grants)
                    fallback.assert_not_called()
                    reply = send.await_args.args[1]
                    if case in ("view", "input", "saved", "read only"):
                        self.assertTrue(reply["extended"])
                        self.assertEqual(reply["control"], case == "input")
                        run.assert_awaited_once()
                    else:
                        self.assertIn("error", reply)
                        run.assert_not_awaited()
                    self.assertFalse(sharing.extended)
                    if grants:
                        sharing.approve.assert_not_awaited()

    async def test_release_session_after_encoder_error(self):
        source = portal.Portal(False, "light")
        source.bus = Mock(connected=True)
        source.session = "/session"
        source.call = AsyncMock()
        source.process = Mock(communicate=AsyncMock(side_effect=OSError))
        with self.assertRaises(OSError):
            await source.close()
        source.call.assert_awaited_once_with(portal.SESSION, "Close", path="/session")
        source.bus.disconnect.assert_called_once()

    async def test_no_window_or_key_commands(self):
        source = portal.Portal(True, "light")
        live = mirror.Live(source, None)
        for op in ("windows", "focus", "prev", "window", "next", "frame", "key"):
            with self.assertRaises(ValueError):
                await live.commands(None, AsyncMock(return_value=dict(op=op)))


class LifecycleMatrix(TestCase):
    def test_approval_disconnect_and_reuse(self):
        asyncio.run(self.exercise())

    async def exercise(self):
        sharing = mirror.Mirror()
        main = Mock()
        main.is_closing.return_value = False
        main.get_extra_info.return_value = ("127.0.0.1", 10)
        host = SimpleNamespace(sessions={main: "device"}, devices={"device": "Phone"})
        rng = random.Random(1949)
        profiles = list(portal.PROFILES)

        async def start(source):
            source.size = size
            opened.append(source.profile)

        async def approve(name, ip, scope):
            self.assertEqual(scope, "extend_touch" if touch else "extend")
            if interrupt:
                reader.feed_eof()
                await asyncio.Future()
            return decision

        async def send(writer, packet):
            replies.append(packet)

        async def run(live, stream, read):
            self.assertTrue(sharing.extended)
            self.assertFalse(live.context)
            self.assertEqual(live.source.size, size)
            self.assertIs(sharing.main, main)
            raise EOFError

        sharing.approve = approve
        with patch.dict(os.environ, XDG_SESSION_TYPE="wayland"), patch.object(portal.Portal, "start", start), \
                patch.object(mirror.Live, "run", run):
            for i in range(2052):
                reader = asyncio.StreamReader()
                size = [rng.randrange(320, 4096), rng.randrange(320, 4096)]
                replies, opened = [], []
                touch = bool(i % 2)
                decision = rng.choice((None, False, True))
                interrupt = i % 11 == 0
                profile = profiles[i % 3]
                await sharing.serve(host, "device", reader, main, None, send, live=True,
                                    context=True, profile=profile, touch=touch)
                self.assertIsNone(sharing.owner)
                self.assertIsNone(sharing.task)
                self.assertIsNone(sharing.control)
                self.assertFalse(sharing.extended)
                if interrupt:
                    self.assertFalse(replies or opened)
                elif decision is None:
                    self.assertFalse(opened)
                    self.assertIn("error", replies[0])
                else:
                    self.assertEqual(opened, [profile])
                    self.assertEqual(replies, [dict(live=True, extended=True, control=touch and decision,
                                                   profile=profile, width=size[0], height=size[1],
                                                   **({"cursor": True} if touch and decision else {}))])


class NativePanel(TestCase):
    def test_busy_compositor(self):
        asyncio.run(self.exercise_input())

    async def exercise_input(self):
        display = portal.Portal(True, "smooth")
        display.independent = True
        display.node = 44
        display.session = "/session"
        display.bus = Mock(connected=True)
        events = []
        started = asyncio.Event()
        resume = asyncio.Event()
        finished = asyncio.Event()

        async def send(op, point):
            events.append((op, point))
            if op == "press":
                started.set()
                await resume.wait()
            if op == "release":
                finished.set()

        display.panel = SimpleNamespace(send=send)
        live = mirror.Live(display, None)
        delivery = asyncio.create_task(live.deliver_touch())
        try:
            async with asyncio.timeout(30):
                for i in range(2052):
                    events.clear()
                    resume.clear()
                    started.clear()
                    finished.clear()
                    w, h = (720, 1280) if i % 2 else (1280, 720)
                    live.queue_touch("press", [i % w, i % h])
                    await started.wait()
                    for j in range(3 + i % 80):
                        x, y = (i * 7 + j) % w, (i + j * 3) % h
                        live.queue_touch(*mirror.action(dict(op="move", x=(x+.5)/w, y=(y+.5)/h),
                                                       True, (w, h), True))
                    live.queue_touch("release", None)
                    self.assertEqual(len(live.pending), 2)
                    resume.set()
                    await finished.wait()
                    self.assertEqual(events, [
                        ("press", [i % w, i % h]),
                        ("move", [x, y]),
                        ("release", None)])
        finally:
            delivery.cancel()
            await asyncio.gather(delivery, return_exceptions=True)

    def test_touch_boundaries(self):
        asyncio.run(self.boundaries())

    async def boundaries(self):
        display = portal.Portal(True, "light")
        display.independent = True
        display.bus = Mock(connected=True)
        display.node = 19
        panel = display.panel = Mock(send=AsyncMock())
        display.notify = AsyncMock()
        for op in ("tap", "right", "down", "move", "window"):
            with self.assertRaises(ValueError):
                await display.input(op, [55, 28])
        display.notify.assert_not_called()
        await display.input("press", [55, 28])
        with self.assertRaises(ValueError):
            await display.input("press", [2, 4])
        await display.close()
        panel.close.assert_called_once()
        panel.send.assert_awaited_once_with("press", [55, 28])
        display.notify.assert_not_called()


class PanelRouting(TestCase):
    def test_scaled_layouts_and_ambiguous_outputs(self):
        from panel_input import target, translate
        for i in range(2052):
            w, h = 800 + i % 711, 520 + i % 457
            pc = (0, 0, 1920, 1080)
            bounds = (1920, i % 306, w, h)
            outputs = [(b"pc", pc), (b"phone", bounds)]
            region = target(outputs, b"phone")
            self.assertEqual(translate(region, (960, 540), (959, 539)),
                             (1920 + w - 1, bounds[1] + h - 1))
            self.assertEqual(translate(region, (960, 540), (0, 0)), bounds[:2])
            for extra in ([(b"phone", bounds)], [(b"clone", bounds)]):
                with self.assertRaises(RuntimeError):
                    target(outputs + extra, b"phone")
            with self.assertRaises(RuntimeError):
                target(outputs[:1], b"phone")

    def test_inconsistent_stream(self):
        panel = portal.Portal(True, "light")
        panel.independent = True
        panel.mapping = "Virtual-1"
        panel.call = AsyncMock()
        with self.assertRaises(RuntimeError):
            asyncio.run(panel.connect_panel("Virtual-2"))
        panel.call.assert_not_called()
