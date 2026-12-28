import asyncio
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch
from urllib.parse import urlsplit

import page_media as media


class PageMediaTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.page = AsyncMock()
        self.target = ("tab", "document", "https://www.youtube.com/results")
        self.watch = urlsplit("https://www.youtube.com/watch?v=abcdefghijk")
        self.check = Mock()
        self.pulse = AsyncMock()
        self.elapsed = 0

    async def sleep(self, delay):
        self.elapsed += delay

    async def run_action(self, action, readings, budget=10):
        clock = Mock()
        clock.get_running_loop.return_value.time.side_effect = lambda: self.elapsed
        clock.sleep = self.sleep
        with patch.object(media, "asyncio", clock), patch.object(media, "evaluate", side_effect=readings):
            return await media.run(self.page, self.target, action, self.check, self.pulse, budget)

    async def test_bad_result_number_never_reads_page(self):
        for value in [None, True, False, 0, -1, 100, 2.5, "2", [], {}]:
            with self.subTest(value=value), self.assertRaisesRegex(RuntimeError, "result number"):
                await self.run_action(dict(op="play_result", index=value), [])
        self.page.apply.assert_not_awaited()

    async def test_selection_requires_same_id_and_progress(self):
        for url, speed in [(self.watch, 0), (self.watch._replace(query="v=xxxxxxxxxxx"), 1),
                           (self.watch._replace(path="/results"), 1)]:
            with self.subTest(url=url, speed=speed):
                selected = [(self.watch, "abcdefghijk")]
                readings = [(url, i * speed) for i in range(45)]
                result = await self.run_action(dict(op="play_result", index=3), selected + readings)
                self.assertIn("could not be verified", result)

    async def test_only_one_selection_after_loading(self):
        readings = [(self.watch, v) for v in ("empty", "missing", "abcdefghijk", -1, 0, 0, 1)]
        result = await self.run_action(dict(op="play_result", index=3), readings)
        self.assertEqual(result, "Verified playback of video 3.")

    async def test_ended_after_heartbeat(self):
        readings = [(None, True)] + [(None, "waiting")] * 25 + [(None, "ended")]
        result = await self.run_action(dict(op="down_at_end"), readings)
        self.assertIn("once", result)
        self.pulse.assert_awaited_once()
        self.page.apply.assert_awaited_once_with(self.target, "key", None, "DOWN")

    async def test_timeout_does_not_send_key(self):
        result = await self.run_action(dict(op="down_at_end"), [(None, True), (None, "waiting")], .1)
        self.assertIn("expired", result)
        self.page.apply.assert_not_awaited()

    async def test_cancel_at_end(self):
        self.check.side_effect = [None, asyncio.CancelledError()]
        with self.assertRaises(asyncio.CancelledError):
            await self.run_action(dict(op="down_at_end"), [(None, True), (None, "ended")])
        self.page.apply.assert_not_awaited()

    async def test_broken_connection_stops_wait(self):
        self.pulse.side_effect = ConnectionResetError()
        with self.assertRaises(ConnectionResetError):
            await self.run_action(dict(op="down_at_end"), [(None, True)] + [(None, "waiting")] * 25)
        self.page.apply.assert_not_awaited()

    async def test_replaced_tab_blocks_shorts_navigation(self):
        self.page.tab.lock = asyncio.Lock()
        self.page.identity.return_value = ("other", *self.target[1:])
        with self.assertRaisesRegex(RuntimeError, "changed"):
            await self.run_action(dict(op="open_shorts"), [])
        self.page.send.assert_not_awaited()

    async def test_changing_short_twice_does_not_confirm(self):
        urls = [urlsplit("https://www.youtube.com/shorts/" + ch * 11) for ch in "abc"]
        result = await self.run_action(dict(op="next_short"), [(urls[0], [800, 600]), (urls[1], 1), (urls[2], 2)])
        self.assertIn("unconfirmed", result)
        self.page.apply.assert_awaited_once_with(self.target, "key", None, "DOWN")
