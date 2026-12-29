import asyncio
import hashlib
import hmac
import os
import shutil
import subprocess
import tempfile
from types import SimpleNamespace
from unittest import TestCase, IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

from dbus_next import MessageType, Variant

import discovery
import mirror
import portal
import session


class Startup(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = patch.dict(os.environ, XDG_CONFIG_HOME=folder.name)
        env.start()
        self.addCleanup(env.stop)
        self.path = session.startup_path()

    def test_modes(self):
        self.assertEqual(session.startup_mode(), "Off")
        with patch("sys.executable", "/home/Some User/100%/python"):
            session.set_startup("Background", "127.0.0.1", 5050)
        self.assertEqual(session.startup_mode(), "Background")
        data = self.path.read_text()
        self.assertIn('"/home/Some User/100%%/python"', data)
        self.assertIn('--ip "127.0.0.1" --port 5050 --background', data)
        if shutil.which("desktop-file-validate"):
            subprocess.run(["desktop-file-validate", self.path], check=True)
        session.set_startup("Launch app")
        self.assertEqual(session.startup_mode(), "Launch app")
        self.assertNotIn("--background", self.path.read_text())
        session.set_startup("Off")
        self.assertFalse(self.path.exists())

    def test_external_entry(self):
        self.path.parent.mkdir()
        self.path.write_text("Unmanaged")
        for mode in ("Off", "Launch app", "Background"):
            with self.assertRaises(ValueError):
                session.set_startup(mode)
        self.assertEqual(self.path.read_text(), "Unmanaged")

    def test_relaunch(self):
        first = session.Session(self.path.parent)
        self.assertTrue(first.acquire(True))
        self.assertFalse(session.Session(self.path.parent).acquire(False))
        self.assertTrue(first.show_requested())
        self.assertFalse(first.show_requested())
        first.close()
        other = session.Session(self.path.parent)
        self.assertTrue(other.acquire(False))
        other.close()


class Discovery(TestCase):
    def test_signed_packets(self):
        digest = hashlib.sha256(b"token").digest()
        header = discovery.MAGIC + bytes(range(16))
        packet = header + hmac.digest(digest, header, "sha256")
        devices = {digest.hex(): "phone"}
        reply = discovery.reply(packet, devices, "192.168.0.40", 1234)
        self.assertEqual(reply[:21], header)
        self.assertEqual(reply[21:27], bytes([192, 168, 0, 40, 4, 210]))
        self.assertEqual(reply[27:], hmac.digest(digest, reply[:27], "sha256"))
        for bad in (b"", packet[:-1], packet + b"!", header + bytes(32), reply):
            self.assertIsNone(discovery.reply(bad, devices, "127.0.0.1", 1))
        self.assertIsNone(discovery.reply(packet, {}, "127.0.0.1", 1))

    def test_no_loopback_leak(self):
        service = discovery.Discovery(Mock())
        service.endpoint = ("127.0.0.1", 1234)
        service.datagram_received(discovery.MAGIC, ("192.168.0.50", 1234))
        service.devices.assert_not_called()


class Screen(TestCase):
    def test_bounds(self):
        self.assertEqual(mirror.action(dict(op="tap", x=1, y=0), True, (800, 600)), ("tap", [799, 0]))
        for value in (None, [], "0", -1, 1.01, True, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                mirror.action(dict(op="tap", x=value, y=0), True, (800, 600))

    def test_view_only(self):
        for op in (*mirror.BUTTONS, *mirror.SHORTCUTS, "command", None):
            with self.assertRaises(ValueError):
                mirror.action(dict(op=op, x=0, y=0), False, (800, 600))
        self.assertEqual(mirror.action(dict(op="frame"), False, (800, 600)), ("frame", None))

    def test_wayland_never_captures_xwayland(self):
        with patch.dict(os.environ, WAYLAND_DISPLAY="wayland-1", DISPLAY=":1"):
            self.assertIsInstance(mirror.screen(False), portal.Portal)


class Consent(IsolatedAsyncioTestCase):
    async def test_pending_approval_cancelled(self):
        for stop in (True, False):
            sharing = mirror.Mirror()
            waiting = asyncio.Event()

            async def approve(*_):
                waiting.set()
                await asyncio.Future()

            sharing.approve = approve
            sharing.dismiss = Mock()
            writer = Mock()
            writer.get_extra_info.return_value = ("127.0.0.1", 4567)
            writer.is_closing.return_value = False
            host = SimpleNamespace(sessions={writer: "key"}, devices={"key": "Phone"})
            reader = asyncio.StreamReader()
            with patch("mirror.screen") as capture:
                task = asyncio.create_task(sharing.serve(host, "key", reader, writer, None, AsyncMock()))
                await asyncio.wait_for(waiting.wait(), 1)
                if stop:
                    sharing.stop(writer)
                else:
                    reader.feed_eof()
                result, = await asyncio.wait_for(asyncio.gather(task, return_exceptions=True), 1)
                if stop:
                    self.assertIsInstance(result, asyncio.CancelledError)
                else:
                    self.assertIsNone(result)
                capture.assert_not_called()
                sharing.dismiss.assert_called_once()
                self.assertIsNone(sharing.task)


class Portal(IsolatedAsyncioTestCase):
    async def test_channels(self):
        for granted in (True, False):
            source = portal.Portal(granted)
            bus = Mock(unique_name=":1.2", connected=True)
            bus.connect = AsyncMock(return_value=bus)
            handler = None
            calls = []

            def listen(fn):
                nonlocal handler
                handler = fn

            def respond(msg):
                msg._marshall(negotiate_unix_fd=True)
                calls.append(msg.member)
                if msg.member == "OpenPipeWireRemote":
                    return SimpleNamespace(message_type=MessageType.METHOD_RETURN, body=[0], unix_fds=[os.open(os.devnull, os.O_RDONLY)])
                if msg.member in ("CreateSession", "SelectDevices", "SelectSources", "Start"):
                    handle = msg.body[-1]["handle_token"].value
                    path = portal.ROOT + "/request/1_2/" + handle
                    values = {"session_handle": Variant("s", "/session"),
                              "devices": Variant("u", 3),
                              "streams": Variant("a(ua{sv})", [[55, {"size": Variant("(ii)", [1920, 1080])}]])}
                    handler(SimpleNamespace(path=path, interface=portal.REQUEST, member="Response",
                            message_type=MessageType.SIGNAL, body=[0, values]))
                    return SimpleNamespace(message_type=MessageType.METHOD_RETURN, body=[path])
                return SimpleNamespace(message_type=MessageType.METHOD_RETURN)

            bus.add_message_handler.side_effect = listen
            bus.call = AsyncMock(side_effect=respond)
            proc = Mock(stdout=asyncio.StreamReader(), communicate=AsyncMock())
            proc.stdout.feed_data(b"first\xff\xd9second\xff\xd9")
            with patch("portal.MessageBus", return_value=bus), patch("portal.shutil.which", return_value="gst"), \
                    patch("portal.asyncio.create_subprocess_exec", return_value=proc) as start:
                await asyncio.wait_for(source.start(), 2)
                self.assertIn("video/x-raw,format=I420,width=1280,height=720", start.call_args.args)
                self.assertEqual(await source.frame("frame", None), b"second\xff\xd9")
                self.assertEqual(await source.next_frame(), b"second\xff\xd9")
                self.assertFalse(source.frame_ready.is_set())
                self.assertIn("max-rate=30", start.call_args.args)
                self.assertEqual("SelectDevices" in calls, granted)
                if granted:
                    await source.frame("tap", [0, 10])
                    await source.frame("next", None)
                    await source.frame("up", [50, 22])
                    self.assertEqual(calls.count("NotifyKeyboardKeycode"), 4)
                    self.assertEqual(calls.count("NotifyPointerButton"), 2)
                    self.assertEqual(calls.count("NotifyPointerAxisDiscrete"), 1)
                source.signal(SimpleNamespace(message_type=MessageType.SIGNAL, interface=portal.SESSION,
                                              member="Closed", path="/session"))
                with self.assertRaises(RuntimeError):
                    await source.frame("frame", None)
                await source.close()
                proc.kill.assert_called_once()
                bus.disconnect.assert_called_once()
