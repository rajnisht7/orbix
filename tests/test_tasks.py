import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch, call
from types import SimpleNamespace

import radios
from tasks import Tasks, plan, browser

UUID = "12345678-1234-1234-1234-123456789abc"
MAC = "00:11:22:33:44:55"


class RadioTests(unittest.TestCase):
    @patch("radios.run")
    def test_profiles(self, run):
        run.side_effect = ["enabled", f"{UUID}:802-11-wireless:yes:Cafe:5G\n{UUID}:ethernet:no:LAN"]
        self.assertEqual(radios.wifi(), (True, [[UUID, "Cafe:5G", True]]))

    @patch("radios.run")
    def test_paired_only(self, run):
        run.side_effect = ["Powered: yes", f"Device {MAC} Headphones", f"Device {MAC} Headphones\nDevice invalid"]
        self.assertEqual(radios.bluetooth(), (True, [[MAC, "Headphones", True]]))

    @patch("radios.run")
    def test_connect(self, run):
        run.side_effect = ["Powered: yes", "", f"Device {MAC} Headphones", "ok",
                           "Powered: yes", f"Device {MAC} Headphones", f"Device {MAC} Headphones"]
        self.assertEqual(radios.change("bluetooth_connect", "Headphones"), "Connected")
        self.assertIn(call("bluetoothctl", "connect", MAC), run.call_args_list)

    @patch("radios.run")
    def test_wifi_switch(self, run):
        run.side_effect = ["enabled", f"{UUID}:wifi:no:Cafe", "", "enabled", f"{UUID}:wifi:yes:Cafe"]
        with patch("radios.shutil.which", return_value=None):
            self.assertEqual(radios.change("wifi_switch", "Cafe"), "Connected")
        self.assertIn(call("nmcli", "-w", "22", "connection", "up", "uuid", UUID), run.call_args_list)

    @patch("radios.run")
    def test_toggles(self, run):
        for kind in ["wifi", "bluetooth"]:
            for mode in ["on", "off"]:
                wanted = mode == "on"
                with patch("radios." + kind, side_effect=[(not wanted, []), (wanted, [])]):
                    radios.change(kind + "_" + mode, "")
                    self.assertEqual(run.call_args.args[-1], mode)

    @patch("radios.run")
    def test_no_false_success(self, run):
        run.side_effect = ["enabled", "", "ok", "enabled", ""]
        with self.assertRaisesRegex(ValueError, "did not change"):
            radios.change("wifi_off", "")

    def test_unknown_or_ambiguous(self):
        for name in ["x", "head", "--help"]:
            with self.assertRaises(ValueError):
                radios.select([["1", "Head", False], ["2", "Head", False]], name)

    def test_missing_tool(self):
        with patch("subprocess.run", side_effect=FileNotFoundError):
            with self.assertRaisesRegex(ValueError, "Install nmcli"):
                radios.wifi()


class TaskTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)
        self.host = SimpleNamespace(devices={"a", "b"}, agents={"a", "b"}, network={"a"},
                                    apps={"a"}, power={"a"}, lock=asyncio.Lock(), controls=Mock(),
                                    keyboard=Mock(), focus_lock=asyncio.Lock(), media=Mock())
        self.host.controls.apply.side_effect = lambda msg: {msg["type"]: msg.get("value")}
        self.tasks = Tasks(self.host, self.path)
        self.addCleanup(self.tasks.close)

    def add(self, **fields):
        self.tasks.submit("a", {"op": "add", "action": "lock", "confirmed": True, **fields})
        return self.tasks.jobs[0]

    async def wait(self, job):
        await asyncio.wait_for(self.tasks.timers[job["id"]], 2)
        self.assertIn("ended", job)

    async def test_private_chat_is_not_saved_in_history(self):
        thread = "a" * 32
        for options in [dict(thread="bad", resume=True), dict(thread=thread, resume="false"),
                        dict(thread=thread, resume=False, delay=1)]:
            with self.assertRaises(ValueError):
                self.add(action="browse", value="brave|private|youtube|tmkoc", **options)
        with patch.object(self.tasks.private_tabs, "visit", return_value="Accepted") as visit:
            job = self.add(action="browse", value="brave|private|youtube|tmkoc", thread=thread, resume=True)
            await self.wait(job)
            self.assertEqual(job["state"], "completed")
            self.assertEqual(visit.await_args.args[:4], ("a", thread, "brave|private|youtube|tmkoc", True))
            for secret in ("tmkoc", thread):
                self.assertNotIn(secret, self.tasks.path.read_text())
                self.assertNotIn(secret, str(self.tasks.history("a")))

    async def test_delay_and_edit(self):
        first = self.add(delay=900)
        self.assertEqual(first["due"] - first["created"], 900)
        job = self.add(op="edit", id=first["id"], action="volume", value="31")
        await self.wait(job)
        self.assertEqual(job["created"], first["created"])
        self.assertEqual(job["state"], "completed")
        self.host.controls.apply.assert_called_once_with({"type": "volume", "value": 31, "confirmed": True})
        with self.assertRaises(ValueError):
            self.tasks.delete("a", job)

    async def test_timer(self):
        job = self.add(delay=1)
        await self.wait(job)
        self.assertGreaterEqual(job["ended"], job["due"])

    async def test_isolation(self):
        job = self.add(delay=100)
        self.assertFalse(self.tasks.history("b"))
        with self.assertRaises(ValueError):
            self.tasks.delete("b", job)
        with self.assertRaises(ValueError):
            self.tasks.submit("b", dict(job, op="edit", action="mute", confirmed=True))
        self.tasks.delete("a", job)
        self.assertFalse(self.tasks.history("a"))
        self.host.controls.apply.assert_not_called()

    async def test_revoked_before_execution(self):
        job = self.add()
        self.host.power.clear()
        await self.wait(job)
        self.assertIn("Power", job["reason"])
        self.assertEqual(job["state"], "failed")
        self.host.controls.apply.assert_not_called()

    async def test_access(self):
        for group, action in [("agents", "mute"), ("apps", "youtube_check"), ("network", "wifi_off"), ("power", "restart")]:
            access = getattr(self.host, group)
            access.remove("a")
            with self.assertRaises(ValueError):
                self.add(action=action)
            access.add("a")
        with self.assertRaises(ValueError):
            self.add(op="radio", action="shutdown")
        with self.assertRaises(ValueError):
            self.add(confirmed=False)

    async def test_invalid(self):
        for fields in [dict(action="shell"), dict(action="lock", value="hello"), dict(action="mute", delay=True),
                       dict(action="wifi_switch"), dict(action="volume", value="101"), dict(action="brightness", value="0"),
                       dict(action="suspend", delay=-2), dict(action="mute", delay=604801), dict(action=[])]:
            with self.assertRaises(ValueError):
                plan(fields)

    async def test_host_restart_and_unpair(self):
        self.add(delay=999)
        self.tasks.close()
        new = Tasks(self.host, self.path)
        self.assertEqual(new.history("a")[0]["state"], "failed")
        self.assertFalse(new.timers)
        new.revoke("a")
        self.assertEqual(Tasks(self.host, self.path).jobs, [])

    async def test_failure(self):
        with patch("radios.change", side_effect=ValueError("not paired")):
            job = self.add(action="bluetooth_connect", value="phone")
            await self.wait(job)
            self.assertEqual(job["reason"], "not paired")
            self.assertEqual(job["state"], "failed")

    async def test_search(self):
        with patch("tasks.subprocess.run") as run:
            job = self.add(action="web_search", value="a & b")
            await self.wait(job)
            self.assertEqual(run.call_args.args[0], ["xdg-open", "https://www.google.com/search?q=a+%26+b"])

    async def test_app(self):
        with patch("tasks.installed", return_value=[("Firefox", "firefox", "path")]), patch("tasks.launch") as launch:
            job = self.add(action="launch", value="firefox")
            await self.wait(job)
            launch.assert_called_once_with("path")

    async def test_conditional_search(self):
        replies = [[dict(page="browsers", rows=[["1", "One", ""], ["2", "Two", ""]])],
                   [dict(page="tabs", rows=[["a", "News"]])],
                   [dict(page="tabs", rows=[["b", "Cat - YouTube"]])]]
        with patch("tasks.Desktop.execute", new=AsyncMock(side_effect=replies)), patch("tasks.subprocess.run") as run:
            await browser(self.host, "youtube_if_open", "abc", lambda: True)
            self.assertEqual(run.call_args.args[0][1], "https://www.youtube.com/results?search_query=abc")
        with patch("tasks.Desktop.execute", new=AsyncMock(return_value=[dict(page="browsers", rows=[])])), patch("tasks.subprocess.run") as run:
            result = await browser(self.host, "youtube_if_open", "abc", lambda: True)
            self.assertIn("skipped", result)
            run.assert_not_called()

    async def test_now_playing(self):
        self.host.media.handle = AsyncMock(return_value=dict(title="Sample", artist="Band"))
        job = self.add(action="now_playing")
        await self.wait(job)
        self.assertEqual(job["reason"], "Sample · Band")

    async def test_system_status(self):
        with patch("tasks.Monitor.sample", return_value=dict(cpu=20, battery=60)):
            job = self.add(action="system_status")
            await self.wait(job)
            self.assertEqual(job["reason"], "Battery 60% · CPU 20%")

    async def test_unreadable_browser_then_match(self):
        replies = [[dict(page="browsers", rows=[["1", "One", ""], ["2", "Two", ""]])],
                   [dict(page="error", note="No titles")],
                   [dict(page="tabs", rows=[["b", "Clip - YouTube"]])]]
        with patch("tasks.Desktop.execute", new=AsyncMock(side_effect=replies)):
            job = self.add(action="youtube_check")
            await self.wait(job)
            self.assertEqual(job["reason"], "YouTube found in a tab title")

    async def test_profile_activation(self):
        path = "/org/freedesktop/NetworkManager/Settings/8"
        with patch("radios.run", side_effect=[f"(objectpath '{path}',)", "ok"]) as run, \
                patch("radios.shutil.which", return_value="/usr/bin/gdbus"):
            radios.activate(UUID)
            self.assertEqual(run.call_args.args[-3:], (path, "/", "/"))

    def workflow(self, *steps):
        import json
        return self.add(action="workflow", value=json.dumps(steps))

    def ensure(self):
        return dict(action="site", value="youtube", when="tab_missing", match="YouTube")

    async def test_no_browser_opens_homepage(self):
        with patch("desktop.windows", return_value=[]), patch("tasks.subprocess.run") as run:
            job = self.workflow(self.ensure())
            await self.wait(job)
            self.assertEqual(job["state"], "completed")
            self.assertEqual(run.call_count, 1)
            self.assertEqual(run.call_args.args[0], ["xdg-open", "https://www.youtube.com/"])

    async def test_active_youtube_does_not_scan_or_open(self):
        with patch("desktop.windows", return_value=[("Clip - YouTube", "Brave", "1", False)]) as windows, \
                patch("tasks.open_site") as launch:
            job = self.workflow(self.ensure())
            await self.wait(job)
            self.assertIn("already open", job["reason"])
            windows.assert_awaited_once()
            launch.assert_not_called()

    async def test_same_browser_multiple_windows_and_background_tab(self):
        for title, opened in [("Music - YouTube", False), ("News", True)]:
            replies = [[dict(page="browsers", rows=[["1", "Home", "Brave"], ["2", "News", "Brave"]])],
                       [dict(page="tabs", rows=[["a", "Inbox", ""]])],
                       [dict(page="tabs", rows=[["b", title, ""]])]]
            with patch("tasks.Desktop.execute", new=AsyncMock(side_effect=replies)), patch("tasks.open_site") as launch:
                job = self.workflow(self.ensure())
                await self.wait(job)
                self.assertEqual(job["state"], "completed")
                self.assertEqual(launch.call_count, int(opened))

    async def test_partial_scan_blocks_duplicate_and_later_steps(self):
        replies = [[dict(page="browsers", rows=[["1", "Other", "Firefox"]])],
                   [dict(page="tabs", rows=[["a", "Home", ""]], note="Partial list")]]
        with patch("tasks.Desktop.execute", new=AsyncMock(side_effect=replies)), patch("tasks.open_site") as launch:
            job = self.workflow(self.ensure(), dict(action="mute", value="", when="always", match=""))
            await self.wait(job)
            self.assertEqual(job["state"], "failed")
            self.assertIn("unreadable", job["reason"])
            launch.assert_not_called()
            self.host.controls.apply.assert_not_called()

    async def test_unreadable_first_window_later_match(self):
        replies = [[dict(page="browsers", rows=[["1", "Other", "Firefox"], ["2", "Page", "Brave"]])],
                   [dict(page="error", rows=[])], [dict(page="tabs", rows=[["b", "YouTube", ""]])]]
        with patch("tasks.Desktop.execute", new=AsyncMock(side_effect=replies)), patch("tasks.open_site") as launch:
            job = self.workflow(self.ensure())
            await self.wait(job)
            self.assertIn("already open", job["reason"])
            launch.assert_not_called()

    async def test_preflight_checks_all_steps(self):
        first = dict(action="mute", value="", when="always", match="")
        self.host.power.clear()
        for invalid in [dict(first, action="restart"), dict(first, action="shell"), dict(first, action="workflow"),
                        dict(first, when="maybe"), dict(first, value="https://example.com", action="site"),
                        dict(first, action="shortcut", value="CTRL+Q"), dict(first, match="ignored")]:
            with self.assertRaises(ValueError):
                self.workflow(first, invalid)
        with self.assertRaises(ValueError):
            self.workflow(*([first] * 11))
        self.assertFalse(self.tasks.jobs)

    async def test_window_condition_and_sequence(self):
        with patch("workflow.windows", return_value=[("News", "Firefox", "a", True)]), patch("tasks.launch") as launch:
            job = self.workflow(dict(action="launch", value="Firefox", when="app_missing", match="Firefox"),
                                dict(action="volume", value="35", when="always", match=""))
            await self.wait(job)
            self.assertEqual(job["state"], "completed")
            launch.assert_not_called()
            self.host.controls.apply.assert_called_once_with(dict(type="volume", value=35, confirmed=True))

    async def test_shortcut_focus(self):
        browser = [("Inbox", "Brave", "1", True)]
        with patch("workflow.windows", side_effect=[browser, [("Home", "Terminal", "2", True)]]):
            job = self.add(action="shortcut", value="new_tab")
            await self.wait(job)
            self.assertEqual(job["state"], "failed")
            self.host.keyboard.press.assert_not_called()
        with patch("workflow.windows", return_value=browser):
            job = self.add(action="shortcut", value="new_tab")
            await self.wait(job)
            self.assertEqual(job["state"], "completed")
            self.assertEqual(self.host.keyboard.press.call_args.args[:2], ("T", 1))

    async def test_launch_else_focus_uses_one_guard_and_verifies_focus(self):
        rows = [("A song title", "Spotify", "player", True)]
        missing = dict(when="app_missing", match="Spotify", action="launch", value="Spotify")
        present = dict(when="app_open", match="Spotify", action="focus", value="Spotify")
        for running in (False, True):
            with patch("workflow.windows", side_effect=[rows if running else [], rows]) as inspect, \
                    patch("desktop.windows", return_value=rows) as windows, \
                    patch("tasks.installed", return_value=[("Spotify", "spotify", "spotify.desktop")]), \
                    patch("tasks.launch") as launch:
                job = self.workflow(missing, present)
                await self.wait(job)
                self.assertEqual(job["state"], "completed", job["reason"])
                self.assertEqual(inspect.await_count, 2 if running else 1)
                if running:
                    launch.assert_not_called()
                    windows.assert_awaited_with("player")
                else:
                    launch.assert_called_once_with("spotify.desktop")
                    windows.assert_not_awaited()

    async def test_full_monitor_result_in_workflow(self):
        self.host.media.handle = AsyncMock(return_value=dict(title="Now playing"))
        with patch("tasks.Monitor.sample", return_value=dict(battery=85, cpu=25, ram=73, disk=51)):
            job = self.workflow(*[dict(action=a, value="", when="always", match="")
                                  for a in ("system_status", "now_playing")])
            await self.wait(job)
            self.assertIn("Disk 51%", job["reason"])
            self.assertIn("Now playing", job["reason"])

    async def test_missing_browser_before_close(self):
        with patch("browse.command", side_effect=ValueError("Missing")), patch("pages.close_site") as close:
            job = self.workflow(dict(action="close_site", value="youtube", when="always", match=""),
                                dict(action="browse", value="brave|private|youtube|test", when="always", match=""))
            await self.wait(job)
            self.assertEqual(job["state"], "failed")
            close.assert_not_called()

    async def test_private_task_redaction(self):
        query = "never store this phrase"
        value = "brave|private|web|" + query
        with patch("browse.launch", return_value="Browser launch requested") as launch:
            job = self.add(action="browse", text=query, value=value)
            self.assertNotIn(query, self.tasks.path.read_text())
            self.assertNotIn(query, str(self.tasks.history("a")))
            await self.wait(job)
            self.assertEqual(launch.call_args.args[0], value)
            self.assertNotIn(query, str(job))
            self.assertNotIn(query, self.tasks.path.read_text())
            job = self.workflow(dict(action="browse", value=value, when="always", match=""))
            await self.wait(job)
            self.assertNotIn(query, self.tasks.path.read_text())
            self.assertTrue(self.tasks.history("a")[0]["private"])

    async def test_private_access_and_cancel(self):
        self.host.apps.clear()
        with self.assertRaises(ValueError):
            self.add(action="browse", value="brave|private|web|test")
        self.host.apps.add("a")
        job = self.add(action="browse", value="brave|private|web|test", delay=600)
        self.tasks.delete("a", job)
        self.assertFalse(self.tasks.jobs)
