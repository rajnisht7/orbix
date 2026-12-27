import asyncio
import io
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase, IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

from PIL import Image

from streams import Device, pixels, webcam_device


class Camera(TestCase):
    def test_rotation(self):
        picture = Image.new("RGB", (640, 480), "red")
        picture.paste("blue", (320, 0, 640, 480))
        data = io.BytesIO()
        picture.save(data, "JPEG")
        for rotation, first, second in ((0, (100, 220), (550, 220)), (90, (320, 100), (320, 380)),
                                        (180, (550, 220), (100, 220)), (270, (320, 380), (320, 100))):
            frame = Image.frombytes("RGB", (640, 480), pixels(data.getvalue(), rotation))
            self.assertGreater(frame.getpixel(first)[0], 240)
            self.assertGreater(frame.getpixel(second)[2], 240)

    def test_invalid_frames(self):
        with self.assertRaises(OSError):
            pixels(b"bad", 0)
        for fmt, size in (("JPEG", (1921, 1)), ("JPEG", (1600, 1600)), ("PNG", (4, 4))):
            data = io.BytesIO()
            Image.new("RGB", size).save(data, fmt)
            with self.assertRaises((OSError, ValueError)):
                pixels(data.getvalue(), 0)

    def test_no_physical_camera(self):
        with tempfile.TemporaryDirectory() as folder:
            entry = Path(folder) / "video0"
            entry.mkdir()
            (entry / "name").write_text("Orbix")
            with self.assertRaises(RuntimeError):
                webcam_device(Path(folder))


class Streams(IsolatedAsyncioTestCase):
    async def test_oversize_and_rotation_rejected_before_payload(self):
        for length, rotation in ((0, 0), (2097153, 0), (80, 4)):
            reader = asyncio.StreamReader()
            reader.feed_data(length.to_bytes(4, "big") + bytes([rotation]))
            with self.assertRaises(ValueError):
                await Device("camera").run(reader, Mock())

    async def test_mic_partial_setup(self):
        mic = Device("mic")
        with patch("streams.pactl", AsyncMock(side_effect=["12", RuntimeError(), ""])) as command:
            with self.assertRaises(RuntimeError):
                await mic.start()
            await mic.close()
            command.assert_awaited_with("unload-module", "12")

    async def test_cleanup_order(self):
        mic = Device("mic")
        mic.modules = ["12", "13"]
        with patch("streams.pactl", AsyncMock(side_effect=[RuntimeError(), ""])) as command:
            await mic.close()
            self.assertEqual([c.args for c in command.await_args_list],
                             [("unload-module", "13"), ("unload-module", "12")])

    async def test_control_disconnect_only_preserves_background_playback(self):
        from streams import Streams
        streams = Streams()
        main = object()
        for background in (False, True):
            streams.listener = "phone" if background else None
            for name in ("listen", "mic", "camera"):
                job = Mock()
                job.cancelling.return_value = 0
                streams.active[name] = main, job
            streams.disconnect(main)
            for name, (_, job) in streams.active.items():
                self.assertEqual(job.cancel.called, not background or name != "listen")
            streams.stop(kind="listen")
            self.assertTrue(streams.active["listen"][1].cancel.called)

    async def test_listen_uses_only_monitor(self):
        device = Device("listen")
        proc = SimpleNamespace(returncode=None)
        with patch("streams.pactl", AsyncMock(return_value="speakers")), patch("streams.shutil.which", return_value="parec"), \
                patch("streams.asyncio.create_subprocess_exec", return_value=proc) as launch:
            await device.start()
            self.assertIn("--device=speakers.monitor", launch.call_args.args)
            self.assertIn("--channels=2", launch.call_args.args)
