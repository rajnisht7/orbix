import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import agent
from controls import Controls
from media import Player
from tasks import Tasks, plan


def step(action, value="", when="always", match=""):
    return dict(action=action, value=value, when=when, match=match)


def player(status="Playing", position=5000, title="Test"):
    return Player("player", status, title, {
        "Metadata": {"mpris:length": SimpleNamespace(value=20000000)},
        "CanSeek": True, "Position": position * 1000}, ":1.2")


class AgentTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.levels = {"volume": 60, "brightness": 40, "muted": False}
        self.controls = Mock()
        self.controls.state.side_effect = lambda: self.levels.copy()
        self.controls.apply.side_effect = self.apply
        self.bus = SimpleNamespace(discover=AsyncMock(return_value=[player()]), call=AsyncMock(),
                                   describe=AsyncMock(return_value=player("Paused")), seek=AsyncMock())
        self.host = SimpleNamespace(devices={"a", "b"}, agents={"a", "b"}, power={"a"},
                                    apps={"a"}, network={"a"}, controls=self.controls, lock=asyncio.Lock(),
                                    media=SimpleNamespace(mpris=self.bus), keyboard=Mock(), focus_lock=asyncio.Lock())
        self.tasks = Tasks(self.host, Path(folder.name))
        self.addCleanup(self.tasks.close)

    def apply(self, msg):
        field = msg["type"]
        self.levels["muted" if field == "set_mute" else field] = msg["value"]
        return self.levels.copy()

    def submit(self, *steps, owner="a"):
        self.tasks.submit(owner, dict(action="workflow", value=json.dumps(steps), op="add", confirmed=True))
        return self.tasks.jobs[0]

    async def finish(self, job, expected="completed"):
        await asyncio.wait_for(self.tasks.timers[job["id"]], 5)
        self.assertEqual(job["state"], expected, job["reason"])
        return job["reason"]

    async def test_observations_follow_permissions(self):
        self.assertEqual((await self.tasks.capabilities("b"))["observations"], [])
        self.assertEqual(set((await self.tasks.capabilities("a"))["observations"]),
                         {"app", "browser", "tab", "wifi", "bluetooth"})

    async def test_recovery_only_before_dispatch(self):
        with patch("tasks.installed", return_value=[]) as apps, patch("tasks.launch") as launch:
            def submit():
                self.tasks.submit("a", dict(op="add", confirmed=True, action="launch", value="Missing"))
                return self.tasks.jobs[0]

            job = submit()
            await self.finish(job, "failed")
            self.assertEqual(job["missing"], "app")
            launch.assert_not_called()
            job = self.submit(step("volume", "23"), step("launch", "Missing"))
            await self.finish(job, "failed")
            self.assertNotIn("missing", job)
            apps.return_value = [("Missing", "id", "path")]
            launch.side_effect = ValueError("Launch failed")
            job = submit()
            await self.finish(job, "failed")
            self.assertNotIn("missing", job)
            launch.assert_called_once()

    async def test_match_uses_updated_level_and_clamps(self):
        await self.finish(self.submit(step("volume", "0"), step("match_level", "brightness|volume")))
        self.assertEqual(self.levels["brightness"], 1)
        self.levels["volume"] = 125
        await self.finish(self.submit(step("match_level", "brightness|volume")))
        self.assertEqual(self.levels["brightness"], 100)
        del self.levels["volume"]
        await self.finish(self.submit(step("match_level", "brightness|volume")), "failed")
        self.assertEqual(self.controls.apply.call_count, 3)

    async def test_stop_wait(self):
        job = self.submit(step("wait_until", when="muted"), step("volume", "15"))
        for _ in range(100):
            if "Waiting" in job.get("progress", ""):
                break
            await asyncio.sleep(.01)
        self.assertIn("Waiting", job["progress"])
        self.tasks.cancel("a", job)
        await self.finish(job, "cancelled")
        self.controls.apply.assert_not_called()

    async def test_focus_existing(self):
        rows = [("Editor", "Code", "id", True)]
        with patch("workflow.windows", return_value=rows), patch("tasks.browser") as focus, patch("tasks.launch") as launch:
            await self.finish(self.submit(step("ensure_app", "Code")))
            focus.assert_not_awaited()
            launch.assert_not_called()

    async def test_link_must_be_supplied(self):
        url = "https://example.org/path?q=1"
        with patch("browse.start", return_value="Opened") as start:
            with self.assertRaises(ValueError):
                self.submit(step("open_link", url))
            self.tasks.submit("a", dict(op="add", action="open_link", value=url, confirmed=True, text="Open " + url))
            await self.finish(self.tasks.jobs[0])
            start.assert_called_once()
            self.assertEqual(start.call_args.args[0], ["xdg-open", url])

    async def test_preflight_all_steps(self):
        for bad in [step("wait", "301"), step("match_level", "brightness|cpu"),
                    step("open_link", "file:///etc"), step("wait_until", when="tab_open", match="work"),
                    step("seek_seconds", "-1"), step("speed", "0")]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.submit(step("volume", "15"), bad, step("mute_on"))
        self.assertFalse(self.tasks.jobs)
        self.controls.apply.assert_not_called()

    async def test_wait_checks_focus_before_key(self):
        with patch("events.active_window", side_effect=[("A", 1), ("B", 2)]):
            await self.finish(self.submit(step("wait_until", when="unmuted"), step("key", "DOWN")), "failed")
            self.host.keyboard.press.assert_not_called()

    async def test_filtered_catalog(self):
        with patch("events.battery_status", return_value=None):
            info = await self.tasks.capabilities("b")
        self.assertEqual(set(info["tools"]), set(info["actions"]))
        self.assertEqual(info["readings"]["volume"], 60)
        self.assertNotIn("app_missing", info["conditions"])
        self.assertNotIn("charging", info["conditions"])
        self.assertNotIn("wifi_off", info["conditions"])
        self.assertNotIn("shutdown", info["tools"])
        self.assertNotIn("Test", json.dumps(info))

    async def test_legacy_catalog(self):
        info = await self.tasks.capabilities("a", dynamic=False)
        self.assertNotIn("readings", info)
        self.assertNotIn("tools", info)
        self.assertNotIn("volume_by", info["actions"])
        self.controls.state.assert_not_called()

    async def test_browser_verification_does_not_repeat_shortcuts(self):
        with patch("workflow.tab_exists", return_value=False) as inspect:
            await self.finish(self.submit(step("require", when="tab_open", match="Inbox")), "failed")
            inspect.assert_awaited_once()

    async def test_revoke_during_discovery(self):
        async def revoke():
            self.host.agents.clear()
            return []
        self.bus.discover.side_effect = revoke
        with self.assertRaisesRegex(ValueError, "Agent"):
            await self.tasks.capabilities("a")

    async def test_live_conditions_after_a_change(self):
        result = await self.finish(self.submit(step("volume_by", "-20", "volume_above", "50"),
                                               step("mute_on", when="volume_below", match="50"),
                                               step("check", when="muted")))
        self.assertEqual(self.levels["volume"], 40)
        self.assertIn("muted · yes", result)
        self.assertEqual(self.controls.apply.call_count, 2)

    async def test_check_observes_the_new_state(self):
        reason = await self.finish(self.submit(step("mute_on", when="unmuted"), step("check", when="muted")))
        self.assertIn("muted · yes", reason)

    async def test_opposite_guards_only_run_one_branch(self):
        await self.finish(self.submit(step("mute_on", when="unmuted"), step("mute_off", when="muted")))
        self.assertTrue(self.levels["muted"])
        self.controls.apply.assert_called_once()

    async def test_change_clamps_to_supported_range(self):
        await self.finish(self.submit(step("brightness_by", "-100"), step("volume_by", "+100")))
        self.assertEqual((self.levels["brightness"], self.levels["volume"]), (1, 100))

    async def test_missing_reading_stops_plan(self):
        self.levels.clear()
        await self.finish(self.submit(step("volume_by", "5"), step("lock")), "failed")
        self.controls.apply.assert_not_called()

    async def test_retry_read_not_write(self):
        self.controls.apply.side_effect = lambda msg: {}
        self.controls.state.side_effect = [{}, {"volume": 30}]
        result = await self.finish(self.submit(step("volume", "30")))
        self.assertIn("Verified", result)
        self.assertEqual(self.controls.state.call_count, 2)
        self.controls.apply.assert_called_once()

    async def test_mismatch_blocks_next_action(self):
        self.controls.apply.side_effect = lambda msg: {}
        reason = await self.finish(self.submit(step("volume", "5"), step("lock")), "failed")
        self.assertIn("Step 1", reason)
        self.controls.apply.assert_called_once()

    async def test_require_waits_for_window(self):
        with patch("workflow.windows", side_effect=[[], [("Web", "Firefox", "1", True)]]) as read:
            await self.finish(self.submit(step("require", when="app_open", match="Firefox"), step("mute_on")))
        self.assertEqual(read.await_count, 2)
        self.assertTrue(self.levels["muted"])

    async def test_unmet_requirement(self):
        with patch("tasks.asyncio.sleep", new=AsyncMock()):
            reason = await self.finish(self.submit(step("require", when="muted"), step("lock")), "failed")
        self.assertIn("Condition was not met", reason)
        self.controls.apply.assert_not_called()

    async def test_condition_permissions(self):
        for name, match in [("wifi_on", ""), ("bluetooth_on", ""), ("tab_missing", "GitHub")]:
            with self.assertRaises(ValueError):
                self.submit(step("check", when=name, match=match), owner="b")
        self.assertEqual(self.tasks.jobs, [])

    async def test_radio_access_revoked_during_read(self):
        def revoke():
            self.host.network.clear()
            return True, []
        with patch("radios.wifi", side_effect=revoke):
            await self.finish(self.submit(step("volume", "40", "wifi_on")), "failed")
        self.controls.apply.assert_not_called()

    async def test_stop_is_scoped_to_owner(self):
        started = asyncio.Event()
        resume = asyncio.Event()

        async def reading(*args):
            started.set()
            await resume.wait()
            return True

        with patch("agent.condition", side_effect=reading):
            job = self.submit(step("require", when="muted"), step("volume", "70"))
            await asyncio.wait_for(started.wait(), 1)
            self.assertEqual(job["progress"], "Step 1 of 2 · require")
            with self.assertRaises(ValueError):
                self.tasks.cancel("b", job)
            self.tasks.cancel("a", job)
            resume.set()
            await self.finish(job, "cancelled")
        self.controls.apply.assert_not_called()

    async def test_pause_uses_explicit_command_only_once(self):
        self.bus.describe.side_effect = [player(), player("Paused")]
        await self.finish(self.submit(step("pause")))
        self.bus.call.assert_awaited_once()
        self.assertEqual(self.bus.call.await_args.args[-1], "Pause")

    async def test_already_playing_and_ambiguous_player(self):
        await self.finish(self.submit(step("play")))
        self.bus.discover.return_value = [player(), player()]
        await self.finish(self.submit(step("pause")), "failed")
        self.bus.call.assert_not_called()

    async def test_seek_verifies_target_and_track(self):
        self.bus.describe.return_value = player(position=10000)
        await self.finish(self.submit(step("seek_percent", "50")))
        self.assertEqual(self.bus.seek.await_args.args[1], 10000)
        self.bus.describe.return_value = player(position=10000, title="Other")
        await self.finish(self.submit(step("seek_percent", "50")), "failed")

    def test_reject_bad_actions_and_guards(self):
        for invalid in [step("check"), step("require", "text", "muted"),
                        step("mute", when="muted", match="yes"), step("pause", "1"),
                        step("volume_by", "0"), step("brightness_by", "-101"), step("seek_percent", "100"),
                        step("check", when="volume_above", match="101"), step("unknown")]:
            with self.subTest(step=invalid), self.assertRaises(ValueError):
                self.submit(invalid)
        with self.assertRaises(ValueError):
            plan({"action":"check"})

    def test_mute_backend(self):
        with patch("controls.run") as run, patch.object(Controls, "state", return_value={}):
            Controls().apply(dict(type="set_mute", value=True))
            run.assert_called_once_with("wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "1")
