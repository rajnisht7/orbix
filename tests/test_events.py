import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import events
from media import Player
from tasks import Tasks


def player(position=9900, status="Playing", title="Film", owner=":1.2"):
    return Player("demo", status, title, {
        "Metadata": {"mpris:length": SimpleNamespace(value=10000000)},
        "Position": position * 1000}, owner)


class PlaybackTests(unittest.TestCase):
    def test_pause_stall_and_resume(self):
        track = events.Track(player(2000))
        for sample in [player(2000), player(2000, "Paused"), player(2000), player(9999)]:
            self.assertFalse(track.ended(sample))
        self.assertTrue(track.ended(player(10000)))

    def test_skip_and_stop(self):
        for sample in [player(0, title="Next"), player(0, "Stopped")]:
            with self.assertRaisesRegex(ValueError, "before the end"):
                events.Track(player(4000)).ended(sample)
            self.assertTrue(events.Track(player()).ended(sample))

    def test_restart_and_missing_position(self):
        with self.assertRaisesRegex(ValueError, "restarted"):
            events.Track(player()).ended(player(owner=":2.0"))
        with self.assertRaisesRegex(ValueError, "duration"):
            events.Track(player(-1))

    def test_battery(self):
        battery = SimpleNamespace(percent=20, power_plugged=False)
        for event, expected in [("unplugged", True), ("charging", False), ("battery_below:20", False),
                                ("battery_above:19", True), ("battery_below:21", True)]:
            self.assertEqual(events.battery_matches(event, battery), expected)
        with self.assertRaises(ValueError):
            events.battery_matches("charging", None)


class EventTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.bus = SimpleNamespace(discover=AsyncMock(return_value=[player()]),
                                   describe=AsyncMock(return_value=player(10000, "Paused")))
        self.host = SimpleNamespace(devices={"a","b"}, agents={"a","b"}, apps={"a"}, power=set(),
                                    network=set(), keyboard=Mock(), controls=Mock(), lock=asyncio.Lock(),
                                    focus_lock=asyncio.Lock(), media=SimpleNamespace(mpris=self.bus))
        self.host.controls.apply.side_effect = lambda msg: {msg["type"]: msg.get("value")}
        self.tasks = Tasks(self.host, Path(folder.name))
        self.addCleanup(self.tasks.close)
        self.window = self.enterContext(patch("events.active_window", return_value=("Brave", "test")))

    def add(self, **fields):
        self.tasks.submit("a", dict({"op":"add", "confirmed": True, "action":"key", "value":"DOWN",
                                     "trigger":"media_end", "trackId":player().timeline()["trackId"]}, **fields))
        return self.tasks.jobs[0]

    async def finish(self, job, state):
        await asyncio.wait_for(self.tasks.timers[job["id"]], 2)
        self.assertEqual(job["state"], state, job["reason"])

    async def test_capabilities(self):
        with patch("events.psutil.sensors_battery", side_effect=FileNotFoundError):
            a = await self.tasks.capabilities("a")
            b = await self.tasks.capabilities("b")
        self.assertFalse(a["battery"])
        self.assertIn("key", a["actions"])
        self.assertNotIn("key", b["actions"])
        self.assertEqual(a["trackId"], player().timeline()["trackId"])

    async def test_end_once(self):
        await self.finish(self.add(), "completed")
        self.host.keyboard.press.assert_called_once()
        self.assertEqual(self.host.keyboard.press.call_args.args[:2], ("DOWN", 0))

    async def test_focus_changed(self):
        self.window.side_effect = [("Brave","1"), ("Brave","2")]
        await self.finish(self.add(), "failed")
        self.host.keyboard.press.assert_not_called()

    async def test_invalid_playback(self):
        for players in [[], [player(), player()], [player(title="Other")], [player(-1)]]:
            self.bus.discover.return_value = players
            await self.finish(self.add(), "failed")
        self.host.keyboard.press.assert_not_called()

    async def test_disappeared(self):
        self.bus.describe.return_value = None
        await self.finish(self.add(), "failed")
        self.host.keyboard.press.assert_not_called()

    async def test_revoke(self):
        job = self.add()
        await asyncio.sleep(.02)
        self.host.apps.clear()
        await self.finish(job, "failed")
        self.host.keyboard.press.assert_not_called()

    async def test_paused_then_delete(self):
        self.bus.describe.return_value = player(8000, "Paused")
        job = self.add()
        await asyncio.sleep(.2)
        self.assertEqual(job["state"], "pending")
        self.tasks.delete("a", job)
        self.assertFalse(self.tasks.history("a"))
        self.host.keyboard.press.assert_not_called()

    async def test_workflow(self):
        steps = [dict(when="always", match="", action=a, value=v) for a,v in
                 [("volume","30"), ("key","DOWN")]]
        await self.finish(self.add(action="workflow", value=json.dumps(steps)), "completed")
        self.host.controls.apply.assert_called_once()
        self.host.keyboard.press.assert_called_once()

    async def test_reject_invalid(self):
        for fields in [dict(trigger="battery_below:101"), dict(trigger="unknown"), dict(value="CTRL"),
                       dict(delay=1), dict(trackId="bad")]:
            with self.assertRaises(ValueError):
                self.add(**fields)
