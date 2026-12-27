from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import Mock, patch

import observations
import pages
from tasks import Tasks


class Observations(IsolatedAsyncioTestCase):
    def setUp(self):
        self.host = SimpleNamespace(devices={"p"}, apps={"p"}, network={"p"}, agents={"p"})
        self.tasks = SimpleNamespace(host=self.host)
        self.tasks.check = lambda *args: Tasks.check(self.tasks, *args)
        self.writer = Mock()
        self.writer.is_closing.return_value = False

    async def read(self, tool, target=""):
        return await observations.observe(self.tasks, "p", tool, target, self.writer)

    async def test_bad_query(self):
        for tool, name in [("app", ""), ("browser", "unknown"), ("tab", "x\n"), ("clipboard", ""),
                           ("app", "x" * 81), ("app", {}), ([], "")]:
            with self.subTest(tool=tool), self.assertRaises(ValueError):
                await self.read(tool, name)

    async def test_app_results_are_flags(self):
        rows = [("payroll", "Firefox", "id", True)]
        with patch("observations.installed", return_value=[("Firefox", "id", "/private/path")]), \
                patch("observations.windows", return_value=rows):
            result = await self.read("app", "Firefox")
            self.assertEqual(result, dict(installed=True, running=True, focused=True, ambiguous=False))

    async def test_private_and_unknown_tabs(self):
        private = ("Secret · Private Window", "Firefox", "id", True)
        regular = ("Inbox", "Firefox", "id2", True)
        with patch("observations.windows", return_value=[private, regular]), \
                patch("tabs.query", return_value=[]) as query:
            self.assertEqual(await self.read("tab", "Secret"), {"unknown": True})
            query.assert_awaited_once()
            self.assertEqual(query.await_args.args[:2], ("Inbox", None))
            query.return_value = [("Linux - YouTube", 2, False, ("private", "path"))]
            self.assertEqual(await self.read("tab", "YouTube"), dict(found=True, focused=False))
            self.assertEqual(await self.read("tab", "Other"), dict(found=False))

    async def test_inactive_windows_are_not_focused(self):
        with patch("observations.windows", return_value=[("Inbox", "Firefox", "id", False)]), \
                patch("tabs.query") as query:
            self.assertEqual(await self.read("tab", "Other"), {"unknown": True})
            query.assert_not_awaited()

    async def test_connections(self):
        rows = [("hidden address", "Headset", True)]
        with patch("radios.bluetooth", return_value=(True, rows)):
            self.assertEqual(await self.read("bluetooth"), {"enabled": True})
            self.assertEqual(await self.read("bluetooth", "headset"),
                             dict(known=True, enabled=True, connected=True, ambiguous=False))

    async def test_revoked_during_read(self):
        async def revoke(*args):
            self.host.apps.clear()
            return {"found": True}

        with patch("observations.inspect", side_effect=revoke):
            with self.assertRaisesRegex(ValueError, "Apps"):
                await self.read("tab", "Inbox")

    async def test_scoped_permissions(self):
        for group, tool, target in [("agents", "wifi", ""), ("network", "bluetooth", ""),
                                    ("devices", "app", "Code"), ("apps", "browser", "brave")]:
            with self.subTest(group=group), patch.object(self.host, group, set()), \
                    patch("observations.inspect") as spy, self.assertRaises(ValueError):
                await self.read(tool, target)
            spy.assert_not_awaited()
        self.writer.is_closing.return_value = True
        with self.assertRaises(ValueError):
            await self.read("tab", "Inbox")

    async def test_active_page_reused_only_for_exact_url(self):
        rows = [("YouTube", "Brave-browser", "id", True)]
        with patch("pages.windows", return_value=rows), patch("tabs.query", return_value="https://www.youtube.com/"), \
                patch("browse.launch") as launch:
            self.assertIn("already active", await pages.visit("brave|normal|site|youtube", lambda: True))
            launch.assert_not_called()
            self.assertFalse(await pages.current_page("firefox", "https://www.youtube.com/", lambda: True))
            self.assertFalse(await pages.current_page("brave", "https://www.youtube.com/watch", lambda: True))

    async def test_private_never_inspected(self):
        with patch("pages.windows") as windows, patch("browse.launch") as launch:
            await pages.visit("brave|private|site|youtube", lambda: True)
            windows.assert_not_awaited()
            launch.assert_called_once()

    async def test_retry_reads_only(self):
        for final in (True, False):
            with self.subTest(final=final), patch("pages.current_page", side_effect=[False, False, False, final]), \
                    patch("browse.launch", return_value="Requested") as launch, patch("asyncio.sleep"):
                reason = await pages.visit("brave|normal|site|youtube", lambda: True)
                self.assertEqual("Verified" in reason, final)
                launch.assert_called_once()
