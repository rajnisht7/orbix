import io
import unittest
from unittest.mock import AsyncMock, Mock, patch

from PIL import Image

from backlight import Backlight
from clipboard_sync import Clipboard, validate


class Plasma(unittest.TestCase):
    def test_slider_and_next_key(self):
        level = 100

        def bus(*args):
            nonlocal level
            self.assertEqual(args[:2], ("busctl", "--user"))
            if args[-1] == "DisplaysDBusNames":
                return 'as 2 "display0" "display4"'
            if args[-1] == "IsInternal":
                return "b true" if args[4].endswith("/display4") else "b false"
            self.assertEqual(args[4], "/org/kde/ScreenBrightness/display4")
            if args[-1] == "MaxBrightness":
                return "i 1000"
            if args[-1] == "Brightness":
                return f"i {level}"
            self.assertEqual(args[-4:], ("SetBrightness", "iu", "500", "0"))
            level = int(args[-2])
            return ""

        light = Backlight(bus)
        light.override = None
        light.plasma = True
        with patch.object(light, "panel", side_effect=AssertionError("Bypassed Plasma")):
            self.assertEqual(light.read(), 10)
            light.set(50)
            self.assertEqual(light.read(), 50)
            level += 50
            self.assertEqual(light.read(), 55)

    def test_legacy_powerdevil(self):
        run = Mock(side_effect=[OSError(), "i 255", "", "i 128"])
        light = Backlight(run)
        light.plasma = True
        light.override = None
        light.set(50)
        self.assertEqual(run.call_args_list[2].args[-3:], ("setBrightness", "i", "128"))

    @patch("backlight.time.sleep")
    def test_stale_slider_reports_error(self, sleep):
        light = Backlight(Mock())
        with patch.object(light, "desktop", return_value=(100, lambda: 10, Mock())):
            with self.assertRaises(OSError):
                light.set(50)


class ClipboardFormats(unittest.IsolatedAsyncioTestCase):
    @patch("clipboard_sync.shutil.which", return_value="available")
    @patch("clipboard_sync.output", new_callable=AsyncMock)
    async def test_wayland_unicode(self, output, which):
        clipboard = Clipboard()
        clipboard.wayland = True
        text = "Phone → लैपटॉप 🖱\n".encode()
        output.side_effect = [b"text/plain;charset=utf-8\ntext/plain\n", text]
        kind, data, _ = await clipboard.get()
        self.assertEqual((kind, data), ("text", text))
        self.assertEqual(output.call_args.args[0], ["wl-paste", "--no-newline", "--type", "text/plain;charset=utf-8"])

    @patch("clipboard_sync.shutil.which", return_value="available")
    @patch("clipboard_sync.output", new_callable=AsyncMock)
    async def test_sensitive(self, output, which):
        output.return_value = b"text/plain\nx-kde-passwordManagerHint\n"
        with self.assertRaises(ValueError):
            await Clipboard().get()
        self.assertEqual(output.call_count, 1)

    def test_invalid_or_large(self):
        for kind, data in [("image", b"invalid"), ("text", b"\xff"),
                           ("text", b"a" * 262145), ("image", b"a" * 8388609)]:
            with self.assertRaises(ValueError):
                validate(kind, data)

    def test_jpeg_to_png(self):
        stream = io.BytesIO()
        Image.new("RGB", (35, 21), "orange").save(stream, "JPEG")
        result = Image.open(io.BytesIO(validate("image", stream.getvalue())))
        self.assertEqual((result.format, result.size), ("PNG", (35, 21)))


class PhonePreview(unittest.TestCase):
    def test_limit_and_repeat(self):
        from clipboard_sync import Preview
        view = Preview()
        for i in range(11):
            view.update("text", str(i).encode())
        self.assertEqual(len(view.items), 8)
        view.update("text", b"5")
        self.assertEqual(view.items[0][1], b"5")
        self.assertEqual(len(view.items), 8)
        view.update("", b"")
        self.assertEqual(view.current, "")
        self.assertNotEqual(view.ticket, Preview().ticket)

    def test_image_budget(self):
        from clipboard_sync import Preview
        view = Preview()
        view.update("image", b"0" * (7 * 1024 * 1024))
        view.update("image", b"1" * (7 * 1024 * 1024))
        self.assertEqual(len(view.items), 1)
