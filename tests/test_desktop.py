import asyncio
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

from desktop import Desktop, frames
from launcher import installed, launch
from keyboard import Keyboard, CODES, KEYS


class Catalog(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.user, self.system = [Path(temp.name) / folder for folder in ("user", "system")]
        self.user.mkdir()
        self.system.mkdir()
        directories = patch("launcher.application_dirs", return_value=[self.user, self.system])
        directories.start()
        self.addCleanup(directories.stop)

    def add(self, name, extra="", folder=None):
        path = (folder or self.user) / (name + ".desktop")
        path.write_text(f"[Desktop Entry]\nType=Application\nName={name}\nExec=true\n{extra}")
        return path

    def test_hidden_override(self):
        self.add("Example", folder=self.system)
        self.add("Example", "Hidden=true")
        self.assertEqual(installed(), [])

    @patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "KDE"})
    def test_filter(self):
        self.add("Excluded", "NotShowIn=KDE;")
        self.add("Invisible", "NoDisplay=true")
        self.add("Not here", "OnlyShowIn=GNOME;")
        self.add("Broken", "TryExec=absent-executable-test")
        self.add("Dolphin", "OnlyShowIn=KDE;")
        self.assertEqual([name for name, _, _ in installed()], ["Dolphin"])

    @patch("launcher.locale.getlocale", return_value=("hi_IN", "utf8"))
    def test_locale(self, getlocale):
        self.add("Example", "Name[hi]=अनुप्रयोग")
        self.assertEqual(installed()[0][0], "अनुप्रयोग")

    @patch("launcher.subprocess.run")
    def test_launch_path_is_one_argument(self, run):
        path = self.add("Test app")
        launch(path)
        self.assertEqual(run.call_args.args[0], ["gio", "launch", str(path)])
        path.unlink()
        with self.assertRaises(OSError):
            launch(path)

    def test_bounded_frames(self):
        rows = [["x" * 16, "😀" * 165, "अ" * 80] for _ in range(250)]
        parts = frames(9, "apps", rows)
        self.assertEqual([row for part in parts for row in part["rows"]], rows)
        self.assertTrue(all(len(json.dumps(part)) < 4096 for part in parts))
        self.assertTrue(all(part["more"] for part in parts[:-1]))
        self.assertFalse(parts[-1]["more"])


class Requests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.keyboard = Mock()
        self.desktop = Desktop(self.keyboard)

    async def ask(self, op, key="", access=True):
        result = await self.desktop.execute({"serial": 1, "op": op, "id": key}, lambda: access)
        return result[0]

    @patch("desktop.installed")
    async def test_permission_before_discovery(self, scan):
        self.assertEqual((await self.ask("apps", access=False))["page"], "denied")
        scan.assert_not_called()

    @patch("desktop.launch")
    @patch("desktop.installed", return_value=[("Example", "example", Path("/some/entry.desktop"))])
    async def test_scoped_tokens(self, installed, launch):
        first = (await self.ask("apps"))["rows"][0][0]
        self.assertEqual((await self.ask("focus", first))["page"], "error")
        self.assertEqual((await self.ask("launch", "/some/entry.desktop"))["page"], "error")
        second = (await self.ask("apps"))["rows"][0][0]
        self.assertEqual((await self.ask("launch", first))["page"], "error")
        self.assertEqual((await self.ask("launch", second, False))["page"], "denied")
        launch.assert_not_called()
        self.assertEqual((await self.ask("launch", second))["page"], "done")
        launch.assert_called_once_with(Path("/some/entry.desktop"))

    @patch("desktop.windows", new_callable=AsyncMock)
    async def test_normal_window(self, backend):
        backend.return_value = [["Terminal", "org.kde.konsole", "A", True]]
        key = (await self.ask("windows"))["rows"][0][0]
        self.assertEqual((await self.ask("focus", key))["page"], "done")
        backend.assert_awaited_with("A")

    @patch("desktop.tabs.query", new_callable=AsyncMock)
    @patch("desktop.windows", new_callable=AsyncMock)
    async def test_same_browser(self, backend, query):
        backend.return_value = [["Page", "msedge", "A", False], ["Page", "msedge", "B", True],
                                ["InPrivate", "msedge", "C", False], ["Files", "dolphin", "D", False]]
        browsers = (await self.ask("browsers"))["rows"]
        self.assertEqual(len(browsers), 2)
        self.assertNotEqual(browsers[0][2], browsers[1][2])
        self.assertNotEqual(browsers[0][0], browsers[1][0])
        query.return_value = [("Page", 1, True, ("bus", "/3")), ("Page", 2, False, ("bus", "/4"))]
        rows = (await self.ask("openTabs", browsers[1][0]))["rows"]
        self.assertNotEqual(rows[0][0], rows[1][0])
        query.return_value = True
        self.assertEqual((await self.ask("activate", rows[1][0]))["page"], "done")
        backend.assert_any_await("B")
        self.assertEqual(query.await_args.args[1], ("bus", "/4"))
        await self.ask("browsers")
        self.assertEqual((await self.ask("activate", rows[1][0]))["page"], "error")

    @patch("desktop.tabs.query", new_callable=AsyncMock)
    @patch("desktop.windows", new_callable=AsyncMock)
    async def test_focus_failure(self, backend, query):
        backend.return_value = [["Browser", "firefox", "A", False]]
        key = (await self.ask("browsers"))["rows"][0][0]
        self.assertEqual((await self.ask("openTabs", key))["page"], "error")
        query.assert_not_called()

    @patch("desktop.tabs.query", new_callable=AsyncMock, return_value=[])
    @patch("desktop.windows", new_callable=AsyncMock)
    async def test_list_without_accessibility(self, backend, query):
        backend.return_value = [["Browser", "brave", "A", True]]
        key = (await self.ask("browsers"))["rows"][0][0]
        rows = (await self.ask("openTabs", key))["rows"]
        self.assertEqual([r[1] for r in rows], ["Browser"])
        self.keyboard.press.reset_mock()
        self.assertEqual((await self.ask("activate", rows[0][0], False))["page"], "denied")
        self.keyboard.press.assert_not_called()
        await self.ask("activate", rows[0][0])
        self.assertEqual(self.keyboard.press.call_args.args[:2], ("1", 1))


class Keys(unittest.TestCase):
    def setUp(self):
        self.keyboard = Keyboard()
        self.keyboard.device = Mock()

    def test_keymap(self):
        import re
        source = (Path(__file__).parents[1] / "android/Keyboard.java").read_text()
        names = {word.split(":")[0] for row in re.findall(r'row\("(.+?)"\);', source) for word in row.split()}
        self.assertEqual(names, KEYS | {"LEFTMETA"})
        for name in names:
            self.keyboard.press(name, 0, lambda: True)
            self.assertEqual([c.args[1:] for c in self.keyboard.device.write.call_args_list],
                             [(CODES[name], 1), (CODES[name], 0)])
            self.keyboard.device.reset_mock()

    def test_combination(self):
        self.keyboard.press("RIGHT", 5, lambda: True)
        self.assertEqual([c.args[1:] for c in self.keyboard.device.write.call_args_list],
                         [(CODES[k], v) for k, v in [("LEFTCTRL", 1), ("LEFTSHIFT", 1), ("RIGHT", 1),
                                                     ("RIGHT", 0), ("LEFTSHIFT", 0), ("LEFTCTRL", 0)]])

    def test_rejected(self):
        for key, flags in [("POWER", 0), ("A", True), ("L", -1), (1, 0), ("K", 16)]:
            with self.assertRaises(ValueError):
                self.keyboard.press(key, flags, lambda: True)
        self.keyboard.press("A", 0, lambda: False)
        self.keyboard.device.write.assert_not_called()
