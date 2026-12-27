import asyncio
import json
import struct
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, Mock, mock_open, patch

from mirror import Live
from server import read
import webcam
import windows


class Camera(TestCase):
    def test_driver_and_output(self):
        def query(driver, flags):
            def ioctl(device, code, data):
                self.assertEqual(code, 0x80685600)
                struct.pack_into("16s", data, 0, driver)
                struct.pack_into("=II", data, 84, 0x80000001, flags)
            with patch("builtins.open", mock_open()), patch("webcam.fcntl.ioctl", side_effect=ioctl):
                return webcam.loopback("/dev/video10")

        self.assertTrue(query(b"v4l2 loopback", 2))
        self.assertTrue(query(b"v4l2loopback", 3))
        self.assertFalse(query(b"uvcvideo", 2))
        self.assertFalse(query(b"v4l2 loopback", 1))

    def test_selection_rechecked(self):
        choices = {"/dev/video9": "Studio", "/dev/video12": "Virtual"}
        with patch("webcam.cameras", return_value=choices):
            self.assertEqual(webcam.webcam_device(selected="/dev/video12"), "/dev/video12")
            with self.assertRaises(RuntimeError):
                webcam.webcam_device()
            del choices["/dev/video12"]
            self.assertEqual(webcam.webcam_device(), "/dev/video9")
            with self.assertRaises(RuntimeError):
                webcam.webcam_device(selected="/dev/video12")

    def test_setup_commands(self):
        self.assertEqual(webcam.setup_command(True)[1:], ["add", "-n", "Orbix", "-x", "1"])
        self.assertEqual(webcam.setup_command(False)[1:], [
            "v4l2loopback", "devices=1", "card_label=Orbix", "exclusive_caps=1"])

    def test_x11_fallback(self):
        def props(*args):
            if "-root" in args:
                return "_NET_CLIENT_LIST(WINDOW): window id # 0x41, 0x42"
            if "0x41" in args:
                return '_NET_WM_NAME(UTF8_STRING) = "Hidden"\nWM_CLASS(STRING) = "brave", "Brave"'
            return "_NET_WM_WINDOW_TYPE(ATOM) = _NET_WM_WINDOW_TYPE_DOCK"

        with patch("windows.subprocess.check_output", side_effect=OSError), patch("windows.properties", props):
            self.assertEqual(windows.x11(), [["Hidden", "brave.Brave", "0x00000041", False]])


class LiveMirror(IsolatedAsyncioTestCase):
    def setUp(self):
        self.source = SimpleNamespace(size=(1920, 1080), control=True, input=AsyncMock(),
                                      next_frame=AsyncMock(side_effect=[b"one", b"two", b"three"]))
        self.writer = Mock(drain=AsyncMock())
        self.live = Live(self.source, self.writer)
        self.reader = asyncio.StreamReader()

    async def test_backpressure_does_not_block_commands(self):
        clicked = asyncio.Event()
        self.source.input.side_effect = lambda *_: clicked.set()
        task = asyncio.create_task(self.live.run(self.reader, read))
        try:
            async with asyncio.timeout(1):
                while self.writer.write.call_count < 4:
                    await asyncio.sleep(.001)
            self.reader.feed_data(b'{"op":"tap","x":0.5,"y":0.5}\n')
            await asyncio.wait_for(clicked.wait(), 1)
            self.source.input.assert_awaited_once_with("tap", [960, 540])
            self.assertEqual(self.source.next_frame.await_count, 2)
            self.reader.feed_data(b'{"op":"ack"}\n')
            async with asyncio.timeout(1):
                while self.writer.write.call_count < 6:
                    await asyncio.sleep(.001)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def test_view_only_cannot_read_titles(self):
        self.source.control = False
        self.reader.feed_data(b'{"op":"windows"}\n')
        with patch("mirror.windows", new_callable=AsyncMock) as listing:
            with self.assertRaises(ValueError):
                await self.live.commands(self.reader, read)
            listing.assert_not_called()

    async def test_tab_buttons_follow_focus(self):
        self.writer.is_closing.return_value = False
        live = Live(self.source, self.writer, context=True)
        for app in ("konsole", "brave-browser", "org.mozilla.firefox", "Dolphin", "microsoft-edge", ""):
            live.focus(app)
        self.assertEqual([json.loads(c.args[0])["tabs"] for c in self.writer.write.call_args_list],
                         [True, False, True, False])
        self.source.control = False
        Live(self.source, self.writer, context=True).focus("Firefox")
        self.live.focus("Firefox")
        self.assertEqual(self.writer.write.call_count, 4)

    async def test_tab_shortcut_checks_fresh_focus(self):
        self.reader.feed_data(b'{"op":"next"}\n{"op":"prev"}\n{"op":"next"}\n')
        self.reader.feed_eof()
        terminal = [("Firefox", "konsole", "1", True), ("Web", "Firefox", "2", False)]
        browser = [("Page", "Brave", "3", True)]
        with patch("mirror.windows", side_effect=[terminal, OSError(), browser]):
            with self.assertRaises(EOFError):
                await self.live.commands(self.reader, read)
        self.source.input.assert_awaited_once_with("next", None)

    async def test_stale_window_id(self):
        with patch("mirror.windows", new_callable=AsyncMock, return_value=[("Browser", "Firefox", "42", False)]) as listing:
            await self.live.switch({"op": "windows"})
            key = json.loads(self.writer.write.call_args.args[0])["rows"][0][0]
            await self.live.switch({"op": "windows"})
            await self.live.switch({"op": "focus", "id": key})
            self.assertEqual(listing.await_count, 2)
            self.assertIn("note", json.loads(self.writer.write.call_args.args[0]))


class CameraSetup(IsolatedAsyncioTestCase):
    async def test_cancelled(self):
        proc = SimpleNamespace(wait=AsyncMock(return_value=126), returncode=126)
        with patch("webcam.Path.exists", return_value=True), \
                patch("webcam.asyncio.create_subprocess_exec", return_value=proc) as launch:
            with self.assertRaisesRegex(RuntimeError, "cancelled"):
                await webcam.create_camera()
            self.assertEqual(launch.call_args.args, ("/usr/bin/pkexec", *webcam.setup_command(True)))

    async def test_created(self):
        proc = SimpleNamespace(wait=AsyncMock(return_value=0), returncode=0)
        with patch("webcam.Path.exists", return_value=True), \
                patch("webcam.asyncio.create_subprocess_exec", return_value=proc), \
                patch("webcam.cameras", return_value={"/dev/video14": "Orbix"}):
            await webcam.create_camera()
