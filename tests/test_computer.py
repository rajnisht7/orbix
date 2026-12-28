import asyncio
import io
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

from PIL import Image

import computer
from keyboard import CODES
from mirror import Mirror


def frame(color):
    stream = io.BytesIO()
    Image.new("RGB", (320, 200), color).save(stream, "JPEG")
    return stream.getvalue()


class ComputerTest(IsolatedAsyncioTestCase):
    def setUp(self):
        self.host = SimpleNamespace(devices={"a": "Test"}, apps={"a"}, agents={"a"}, focus_lock=asyncio.Lock())
        self.source = Mock(size=(640, 400), control=True, frame=AsyncMock(return_value=frame("black")),
                           stroke=AsyncMock(), input=AsyncMock())
        self.writer = Mock(is_closing=Mock(return_value=False), drain=AsyncMock())
        self.reader = Mock(at_eof=Mock(return_value=False))
        self.tap = {"op": "tap", "serial": 1, "x": 500, "y": 500}
        self.windows = [("Test", "App", "id", True)]

    async def run_step(self, msg):
        read = AsyncMock(side_effect=[msg, EOFError()])
        await computer.serve(self.host, "a", self.source, self.reader, self.writer, read, AsyncMock())

    def test_typing(self):
        self.assertEqual(computer.sequence("type", "A!"), [[CODES["LEFTSHIFT"], CODES["A"]],
                                                          [CODES["LEFTSHIFT"], CODES["1"]]])
        self.assertEqual(computer.sequence("key", "Alt+F4"), [[CODES["LEFTALT"], CODES["F4"]]])
        self.assertEqual(len(computer.sequence("type", "".join(map(chr, range(32, 127))))), 95)
        for op, text in [("type", "x\n"), ("type", "a"*121), ("key", "CTRL+CTRL+T"), ("shell", "x")]:
            with self.assertRaises(ValueError):
                computer.sequence(op, text)

    async def test_stale_or_invalid_decisions(self):
        for bad in [dict(serial=2), dict(x=-1), dict(y=True), dict(op="shell"), dict(y=1001)]:
            with patch("mirror.windows", return_value=self.windows), self.assertRaises((RuntimeError, ValueError)):
                await self.run_step({**self.tap, **bad})
        self.source.input.assert_not_awaited()

    async def test_changed_screen(self):
        self.source.frame.side_effect = [frame("black"), frame("white")]
        with patch("mirror.windows", return_value=self.windows), self.assertRaisesRegex(RuntimeError, "Screen changed"):
            await self.run_step(self.tap)
        self.source.input.assert_not_awaited()

    async def test_pointer_only_on_moving_video(self):
        self.source.frame.side_effect = [frame("black"), frame("white")]
        with patch("mirror.windows", return_value=self.windows):
            await self.run_step(dict(op="move", serial=1, x=1000, y=0))
        self.source.input.assert_awaited_once_with("move", [639, 0])
        self.source.stroke.assert_not_awaited()

    async def test_pointer_still_requires_same_window(self):
        other = [("Other", "App", "new", True)]
        with patch("mirror.windows", side_effect=[self.windows, other]), self.assertRaisesRegex(RuntimeError, "changed"):
            await self.run_step(dict(op="move", serial=1, x=500, y=500))
        self.source.input.assert_not_awaited()

    async def test_private_actions_rejected_on_desktop(self):
        for op in ("open_shorts", "next_short", "play_result", "down_at_end", "scroll_up"):
            with self.subTest(op=op), patch("mirror.windows", return_value=self.windows), self.assertRaises(ValueError):
                await self.run_step(dict(op=op, serial=1, index=2))
        self.source.input.assert_not_awaited()
        self.source.stroke.assert_not_awaited()

    async def test_changed_focus(self):
        with patch("mirror.windows", side_effect=[self.windows, []]), self.assertRaisesRegex(RuntimeError, "changed"):
            await self.run_step(dict(op="key", value="ENTER", serial=1))
        self.source.stroke.assert_not_awaited()

    async def test_revoke_during_capture(self):
        async def capture(*args):
            self.host.agents.clear()
            return frame("black")
        self.source.frame.side_effect = capture
        with patch("mirror.windows", return_value=self.windows), self.assertRaisesRegex(RuntimeError, "ended"):
            await self.run_step(self.tap)
        self.writer.write.assert_not_called()

    async def test_saved_mirror_grants_do_not_allow_computer(self):
        mirror = Mirror()
        mirror.approve = AsyncMock(return_value=False)
        self.writer.get_extra_info.return_value = ("127.0.0.1", 1234)
        self.host.sessions = {self.writer: "a"}
        self.reader.read = lambda n: asyncio.sleep(5)
        send = AsyncMock()
        with patch("mirror.screen") as screen:
            await mirror.serve(self.host, "a", self.reader, self.writer, AsyncMock(), send,
                               grants={"mirror", "control"}, computer=True)
            screen.assert_not_called()
        mirror.approve.assert_awaited_once()
        self.assertIn("declined", send.await_args.args[1]["error"])
        self.assertIsNone(mirror.owner)

    async def test_cancel_before_action(self):
        self.reader.at_eof.side_effect = [False, False, True]
        with patch("mirror.windows", return_value=self.windows), self.assertRaisesRegex(RuntimeError, "ended"):
            await self.run_step(self.tap)
        self.source.input.assert_not_awaited()

    def test_visible_effect_excludes_noise_and_handles_color(self):
        self.assertFalse(computer.visible_effect(frame("black"), frame("#010101")))
        self.assertTrue(computer.visible_effect(frame("black"), frame("white")))
        self.assertTrue(computer.changed(frame("#ff0000"), frame("#008200"), None))

    async def test_stale_task_gets_fresh_observation_without_input(self):
        self.source.frame.side_effect = [frame("black"), frame("white"), frame("white"), frame("white")]
        send = AsyncMock()
        read = AsyncMock(side_effect=[self.tap, dict(op="verify", serial=2)])
        with patch("mirror.windows", return_value=self.windows):
            await computer.serve(self.host, "a", self.source, self.reader, self.writer, read, send, 33)
        self.assertEqual(send.await_args_list[1].args[1]["outcome"], "skipped_stale")
        self.source.input.assert_not_awaited()

    async def test_result_changed_before_verification(self):
        self.source.frame.side_effect = [frame("black"), frame("white"), frame("white"), frame("white")]
        send = AsyncMock()
        read = AsyncMock(side_effect=[dict(op="verify", serial=i) for i in (1, 2)])
        with patch("mirror.windows", return_value=self.windows):
            await computer.serve(self.host, "a", self.source, self.reader, self.writer, read, send, 13)
        self.assertEqual(send.await_args_list[1].args[1]["outcome"], "result_changed")
        self.assertTrue(send.await_args.args[1]["stable"])

    async def test_last_input_not_masked_by_earlier_change(self):
        black, white = frame("black"), frame("white")
        self.source.frame.side_effect = [black, black, white, white]
        read = AsyncMock(side_effect=[self.tap, dict(self.tap, serial=2), dict(op="verify", serial=3)])
        send = AsyncMock()
        with patch("mirror.windows", return_value=self.windows), patch("computer.settle", return_value=white):
            await computer.serve(self.host, "a", self.source, self.reader, self.writer, read, send, 13)
        self.assertEqual(send.await_args.args[1], dict(stable=True, effect=False))

    async def test_settle_returns_early_and_bounds_animation(self):
        capture = AsyncMock(side_effect=[b"b", b"b", b"1", b"2", b"3", b"4"])
        with patch("asyncio.sleep"):
            self.assertEqual(await computer.settle(capture, b"a", Mock()), b"b")
            self.assertEqual(await computer.settle(capture, b"0", Mock()), b"4")

    async def test_portal_text_uses_one_focus_subscription(self):
        closed = asyncio.Event()

        async def watch(changed, identity):
            self.assertTrue(identity)
            try:
                changed("id")
                await asyncio.Future()
            finally:
                closed.set()

        keys = computer.sequence("type", "Test 123 " * 10)
        with patch("computer.kwin", side_effect=watch) as monitor:
            await computer.portal_text(self.source, keys, "id", Mock())
        monitor.assert_awaited_once()
        self.assertTrue(closed.is_set())
        self.assertEqual([call.args[0] for call in self.source.stroke.await_args_list], keys)

    async def test_portal_focus_loss_stops_remaining_text(self):
        async def watch(changed, identity):
            changed("id")

            async def switch(stroke):
                changed("other")
                changed("id")

            self.source.stroke.side_effect = switch
            await asyncio.Future()

        with patch("computer.kwin", side_effect=watch), self.assertRaisesRegex(RuntimeError, "focus"):
            await computer.portal_text(self.source, [[1], [2]], "id", Mock())
        self.source.stroke.assert_awaited_once_with([1])

    async def test_portal_monitor_failure_never_types(self):
        with patch("computer.kwin", side_effect=OSError("Disconnected")), self.assertRaises(RuntimeError):
            await computer.portal_text(self.source, [[1], [2]], "id", Mock())
        self.source.stroke.assert_not_awaited()

    async def test_portal_revocation_between_characters(self):
        async def watch(changed, identity):
            changed("id")
            await asyncio.Future()

        allowed = Mock(side_effect=[None, RuntimeError("Revoked")])
        with patch("computer.kwin", side_effect=watch), self.assertRaisesRegex(RuntimeError, "Revoked"):
            await computer.portal_text(self.source, [[1], [2]], "id", allowed)
        self.source.stroke.assert_awaited_once_with([1])


class ScopedInputTest(IsolatedAsyncioTestCase):
    async def test_private_page_revocation_and_replacement(self):
        from tab_screen import TabScreen

        tab = SimpleNamespace(lock=asyncio.Lock(), target="original", call=AsyncMock())
        tabs = {("phone", "chat"): tab}
        host = SimpleNamespace(tasks=SimpleNamespace(private_tabs=SimpleNamespace(tabs=tabs)),
                               apps={"phone"}, agents={"phone"}, devices={"phone"})
        screen = TabScreen(host, "phone", "chat")
        for permission in (host.apps, host.agents, host.devices):
            permission.clear()
            with self.assertRaises(RuntimeError):
                await screen.start()
            permission.add("phone")
        tab.target = "replacement"
        with self.assertRaises(RuntimeError):
            await screen.start()
        tab.call.assert_not_called()

    async def test_scoped_input_does_not_follow_navigation(self):
        from tab_screen import TabScreen

        tab = SimpleNamespace(lock=asyncio.Lock(), target="id", call=AsyncMock())
        tabs = {("phone", "chat"): tab}
        host = SimpleNamespace(tasks=SimpleNamespace(private_tabs=SimpleNamespace(tabs=tabs)),
                               apps={"phone"}, agents={"phone"}, devices={"phone"})
        screen = TabScreen(host, "phone", "chat")
        screen.session = "page"
        tab.call.return_value = {"frameTree": {"frame": {"loaderId": "new", "url": "https://example.org/results"}}}
        with self.assertRaisesRegex(RuntimeError, "changed"):
            await screen.apply(("id", "old", "https://example.org/results"), "type", None, "test")
        with self.assertRaisesRegex(RuntimeError, "changed"):
            await screen.apply(("id", "new", "https://example.org/other"), "key", None, "DOWN")
        with self.assertRaisesRegex(RuntimeError, "in-page"):
            await screen.apply(await screen.focus(), "key", None, "ALT+F4")
        self.assertTrue(all(c.args[0] == "Page.getFrameTree" for c in tab.call.await_args_list))

    async def test_drag_releases_button_on_stop(self):
        from portal import Portal

        portal = SimpleNamespace(node=2, notify=AsyncMock())
        check = Mock(side_effect=[None, None, RuntimeError("Stopped")])
        with self.assertRaisesRegex(RuntimeError, "Stopped"):
            await Portal.drag(portal, [[10, 10], [11, 11]], check, None)
        self.assertEqual(portal.notify.await_args.args, ("PointerButton", "iu", 272, 0))
