"""Permission, lifecycle and dispatch checks without a graphical desktop."""
import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from server import Host
from notifications import Session


def action(name="volume", value="40", when="always", match=""):
    return dict(action=name, value=value, when=when, match=match)


class SkillTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.host = h = Host(Path(self.tmp.name), Mock(), None)
        self.addCleanup(h.close)
        h.devices.update(one="Phone", two="Phone")
        h.set_agent("one", True)
        h.set_agent("two", True)
        h.controls.state.return_value = {"volume": 18}
        h.controls.apply.return_value = {"volume": 40}
        h.media.mpris.discover = AsyncMock(return_value=[])
        self.approve = AsyncMock(return_value=True)
        self.bridge = h.skill
        self.reader = Mock()
        self.reader.at_eof.return_value = False
        self.writer = Mock()
        self.writer.is_closing.return_value = False
        self.writer.transport.get_write_buffer_size.return_value = 0
        await self.bridge.start("one", True, self.approve)

    async def call(self, op, **args):
        return await self.bridge.dispatch(dict(op=op, **args), self.reader, self.writer)

    async def prepare(self, *steps, **kw):
        return (await self.call("prepare", steps=list(steps) or [action()], **kw))["ticket"]

    async def test_disabled_restart_and_read_only(self):
        self.assertEqual(self.bridge.path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.bridge.listener.sockets[0].getsockname()[0], "127.0.0.1")
        first = self.bridge.secret
        self.bridge.stop()
        self.assertFalse(self.bridge.path.exists())
        await self.bridge.start("two", False, self.approve)
        self.assertNotEqual(first, self.bridge.secret)
        result = await self.call("discover")
        self.assertEqual(result["mode"], "read-only")
        self.assertFalse(result["actions"])
        self.assertEqual(result["readings"]["volume"], 18)
        for op in ("notify", "prepare", "run", "screenshot", "page", "page_input"):
            with self.assertRaisesRegex(ValueError, "Read-only"):
                await self.call(op)
        self.approve.assert_not_called()

    async def test_other_profile_and_revoke(self):
        self.host.set_apps("two", True)
        self.assertNotIn("browse", (await self.call("discover"))["actions"])
        with self.assertRaises(ValueError):
            await self.prepare(action("launch", "App"))
        self.host.revoke("two")
        self.assertEqual(self.bridge.owner, "one")
        self.host.revoke("one")
        self.assertFalse(self.bridge.path.exists())

    async def test_nested_and_invalid(self):
        for step in [action("workflow", "[]"), action("volume", "101"), action("wait", "3"),
                     action("shutdown", ""), action("shell", "true"), action("hotkey", "ALT+F4"),
                     action(value=True), action("require", ""), action(when="app_open", match="App"),
                     action(when="wifi_on"), action(value="1\n"), dict(action(), extra=False)]:
            with self.subTest(step=step), self.assertRaises(ValueError):
                await self.prepare(action(), step)
        for extra in [dict(delay=True), dict(delay=-1), dict(trigger="media_end"),
                      dict(trigger="unplugged", delay=2), dict(private_session="a"),
                      dict(trigger="unknown"), dict(track_id="deadbeef")]:
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                await self.prepare(**extra)
        with self.assertRaises(ValueError):
            await self.prepare(*[action()] * 11)
        self.assertFalse(self.host.tasks.jobs)
        self.approve.assert_not_called()

    async def test_denial_disconnect_and_expiry(self):
        for flag in (True, False):
            self.reader.at_eof.return_value = flag
            self.approve.return_value = flag
            ticket = await self.prepare()
            for _ in range(2):
                self.assertEqual((await self.call("run", ticket=ticket))["state"], "denied")
        self.assertEqual(self.approve.await_count, 2)
        ticket = await self.prepare()
        self.bridge.receipts[ticket]["expires"] = 0
        with self.assertRaisesRegex(ValueError, "expired"):
            await self.call("run", ticket=ticket)
        self.host.controls.apply.assert_not_called()

    async def test_two_concurrent_runs_and_cancel_review(self):
        started = asyncio.Event()
        done = asyncio.Event()

        async def review(*args):
            started.set()
            return await done.wait()

        self.bridge.review = review
        ticket = await self.prepare()
        first = asyncio.create_task(self.call("run", ticket=ticket))
        await asyncio.wait_for(started.wait(), 1)
        self.assertEqual((await self.call("run", ticket=ticket))["state"], "reviewing")
        await self.call("cancel", ticket=ticket)
        done.set()
        self.assertEqual((await first)["state"], "cancelled")
        self.host.controls.apply.assert_not_called()

    async def test_revoked_during_review(self):
        self.host.set_apps("one", True)
        ticket = await self.prepare(action(), action("focus", "Editor"))

        async def revoke(*args):
            self.host.set_apps("one", False)
            return True

        self.bridge.review = revoke
        with self.assertRaisesRegex(ValueError, "Apps"):
            await self.call("run", ticket=ticket)
        self.assertEqual((await self.call("result", ticket=ticket))["state"], "aborted")
        self.assertFalse(self.host.tasks.jobs)

    async def test_stop_and_cancel_timer(self):
        for cancel in (True, False):
            ticket = await self.prepare(delay=300)
            await self.call("run", ticket=ticket)
            job = self.host.tasks.jobs[0]
            if cancel:
                await self.call("cancel", ticket=ticket)
            else:
                self.host.set_agent("one", False)
            self.assertEqual(job["state"], "cancelled")
            self.assertNotIn(job["id"], self.host.tasks.timers)
        self.host.controls.apply.assert_not_called()

    async def test_partial_failure_no_replay(self):
        self.host.controls.apply.side_effect = [dict(volume=40), OSError("private details")]
        ticket = await self.prepare(action(), action("mute_on", ""), action())
        data = await self.call("run", ticket=ticket)
        await self.host.tasks.timers[data["id"]]
        reply = await self.call("run", ticket=ticket)
        self.assertEqual(reply["state"], "failed")
        self.assertIn("Step 2", reply["reason"])
        self.assertNotIn("private details", reply["reason"])
        self.assertEqual(self.host.controls.apply.call_count, 2)

    async def test_routine_ownership_revision_and_schedule(self):
        for key in ("one", "two"):
            self.host.routines.handle(key, dict(op="routine_save", name="Music", action="volume",
                                      value="40", at="08:00", trigger="", confirmed=True))
        row, = (await self.call("routines"))["routines"]
        self.assertEqual(self.host.routines.rows[row["id"]]["owner"], "one")
        draft = await self.call("routine", id=row["id"], revision=row["revision"])
        self.assertEqual(draft["preview"]["delay"], 0)
        self.host.routines.rows[row["id"]]["revision"] = "changed"
        with self.assertRaisesRegex(ValueError, "changed"):
            await self.call("run", ticket=draft["ticket"])
        self.approve.assert_not_called()

    async def test_alert_target_and_sensitive_filter(self):
        with self.assertRaises(ValueError):
            await self.call("notify", title="Build", body="Done")
        bridge = self.host.notifications
        bridge.enabled.update(("one", "two"))
        other = Mock()
        bridge.sessions.update(one=Session(self.writer), two=other)
        with self.assertRaisesRegex(ValueError, "Sensitive"):
            await self.call("notify", title="Secret", body="OTP 123456")
        draft = await self.call("notify", title="Build", body="पूरा हुआ")
        for _ in range(2):
            status = await self.call("run", ticket=draft["ticket"])
            self.assertEqual(status["state"], "queued_to_phone")
        self.writer.write.assert_called_once()
        self.assertEqual(json.loads(self.writer.write.call_args.args[0])["body"], "पूरा हुआ")
        other.emit.assert_not_called()

    async def test_screenshot_requires_review_and_closes_source(self):
        with self.assertRaises(ValueError):
            await self.call("screenshot")
        self.host.set_apps("one", True)
        with patch("mirror.screen") as screen:
            source = screen.return_value = AsyncMock()
            self.approve.return_value = False
            with self.assertRaises(ValueError):
                await self.call("screenshot")
            screen.assert_not_called()
            self.approve.return_value = True
            source.next_frame.return_value = b"abc"
            self.assertEqual((await self.call("screenshot"))["image"], "YWJj")
            screen.assert_called_once_with(False)
            source.close.assert_awaited_once()

    async def test_private_scoping_and_stale_image(self):
        self.host.set_apps("one", True)
        with self.assertRaises(ValueError):
            await self.call("page", private_session="other")
        self.bridge.threads.add("tab")
        with patch.object(self.host.tasks.private_tabs, "available", return_value=True), \
                patch("tab_screen.TabScreen") as screen:
            source = screen.return_value = AsyncMock()
            source.focus.return_value = ("target", "doc", "url")
            source.size = (901, 501)
            source.frame.return_value = b"first"
            for stale in ("content", "navigation", "resize", "expiry", None):
                page = await self.call("page", private_session="tab")
                args = dict(x=500, y=500, action="tap", value="", observation=page["observation"])
                if stale == "content":
                    source.frame.return_value = b"new"
                if stale == "navigation":
                    source.focus.return_value = ("target", "new", "url")
                if stale == "resize":
                    source.size = (801, 601)
                if stale == "expiry":
                    self.bridge.observation["expires"] = 0
                if stale:
                    with self.assertRaises(ValueError):
                        await self.call("page_input", **args)
                    source.apply.assert_not_called()
                else:
                    self.assertFalse((await self.call("page_input", **args))["verified"])
                    source.apply.assert_awaited_once_with(("target", "new", "url"), "tap", [400, 300], "")
                with self.assertRaises(ValueError):
                    await self.call("page_input", **args)

    async def test_private_redaction_and_no_fallback(self):
        self.host.set_apps("one", True)
        with patch.object(self.host.tasks.private_tabs, "visit", AsyncMock(return_value="Opened")) as visit:
            draft = await self.prepare(action("browse", "brave|private|youtube|test-private"))
            job = await self.call("run", ticket=draft)
            await self.host.tasks.timers[job["id"]]
            self.assertFalse(visit.await_args.args[3])
            self.assertNotIn("test-private", self.host.tasks.path.read_text())
            thread = visit.await_args.args[1]
            with self.assertRaises(ValueError):
                await self.prepare(action("private_window", "close"), private_session=thread)

    async def test_phone_edit_does_not_cancel_replacement(self):
        ticket = await self.prepare(delay=30)
        data = await self.call("run", ticket=ticket)
        self.host.tasks.submit("one", dict(id=data["id"], op="edit", confirmed=True,
                                           action="brightness", value="70", delay=40))
        timer = self.host.tasks.timers[data["id"]]
        self.assertEqual((await self.call("cancel", ticket=ticket))["state"], "unavailable")
        self.bridge.stop()
        self.assertIs(self.host.tasks.timers[data["id"]], timer)
        self.assertFalse(timer.cancelled())

    async def test_trigger_track_replacement(self):
        ticket = await self.prepare(trigger="media_end", track_id="0" * 32)
        data = await self.call("run", ticket=ticket)
        await self.host.tasks.timers[data["id"]]
        self.assertEqual((await self.call("result", ticket=ticket))["state"], "failed")
        self.host.controls.apply.assert_not_called()
