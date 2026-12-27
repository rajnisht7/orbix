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
