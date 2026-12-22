import unittest
from unittest.mock import AsyncMock, Mock, patch

from tab_scan import TabScan, WindowChanged


class Shortcuts(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.titles = ["Inbox", "Movie", "Music", "Docs"]
        self.current = 1
        self.focus = True
        self.enabled = True
        self.keyboard = Mock()
        self.keyboard.press.side_effect = self.press
        delay = patch("tab_scan.asyncio.sleep", new_callable=AsyncMock)
        delay.start()
        self.addCleanup(delay.stop)

    def press(self, key, mods, allowed):
        if key == "PAGEDOWN":
            self.assertEqual(mods, 1)
            self.current = (self.current + 1) % len(self.titles)
        else:
            self.assertEqual(mods, self.mods)
            self.current = len(self.titles) - 1 if key == "9" else int(key) - 1

    async def windows(self):
        return [[self.titles[self.current], self.app, "a", self.focus], ["Other", self.app, "b", not self.focus]]

    def scan(self, app="brave-browser", mods=1):
        self.app, self.mods = app, mods
        return TabScan(self.keyboard, self.windows, "a", app, lambda: self.enabled)

    async def test_browser_shortcuts(self):
        for name, mods in [("brave-browser", 1), ("firefox", 2), ("google-chrome", 1),
                           ("chromium", 1), ("microsoft-edge", 1), ("LibreWolf", 2)]:
            with self.subTest(browser=name):
                self.current = 1
                scan = self.scan(name, mods)
                rows, complete = await scan.read()
                self.assertTrue(complete)
                self.assertEqual([row[0] for row in rows], self.titles)
                self.assertEqual(self.current, 1)
                self.assertTrue(await scan.select(rows[2][3]))
                self.assertEqual(self.current, 2)

    async def test_more_than_nine_tabs_and_reordering(self):
        self.titles = [str(i) for i in range(15)]
        scan = self.scan()
        rows, _ = await scan.read()
        self.assertTrue(await scan.select(rows[12][3]))
        self.assertEqual(self.current, 12)
        self.titles.reverse()
        self.assertFalse(await scan.select(rows[12][3]))

    async def test_adjacent_duplicates(self):
        self.titles = ["One", "Two", "Two", "Three"]
        rows, _ = await self.scan().read()
        self.assertEqual([row[0] for row in rows], self.titles)

    async def test_focus_lost(self):
        self.focus = False
        with self.assertRaises(WindowChanged):
            await self.scan().read()
        self.keyboard.press.assert_not_called()

    async def test_revoked(self):
        self.enabled = False
        with self.assertRaises(WindowChanged):
            await self.scan().read()
        self.keyboard.press.assert_not_called()
