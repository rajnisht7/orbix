import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from urllib.parse import urlsplit

import browse
import page_media
import tasks


class ShortsTests(unittest.IsolatedAsyncioTestCase):
    def test_destination(self):
        self.assertEqual(tasks.plan(dict(action="site", value="shorts")), ("site", "shorts", 0))
        with self.assertRaises(ValueError):
            tasks.plan(dict(action="close_site", value="shorts"))
        self.assertEqual(browse.parse("brave|private|site|shorts"),
                         ("brave", "private", "https://www.youtube.com/shorts"))
        self.assertIn("search_query=shorts", browse.parse("brave|private|youtube|shorts")[2])

    def test_id(self):
        for url in ["https://www.youtube.com/shorts/abcdefghijk?feature=share",
                    "https://m.youtube.com/shorts/abcdefghijk/"]:
            self.assertEqual(page_media.short_id(urlsplit(url)), "abcdefghijk")
        for url in ["https://youtube.com.example.org/shorts/abcdefghijk",
                    "https://www.youtube.com/results?search_query=shorts",
                    "https://www.youtube.com/shorts", "https://www.youtube.com/shorts/abc"]:
            self.assertIsNone(page_media.short_id(urlsplit(url)))

    async def test_no_replay_or_false_success(self):
        url = urlsplit("https://www.youtube.com/shorts/abcdefghijk")
        loop = SimpleNamespace(time=lambda: clock[0])
        async def tick(interval):
            clock[0] += 1
        for current, position in [(url, 1), (url._replace(path="/shorts/zzzzzzzzzzz"), 0)]:
            clock = [0]
            page = AsyncMock()
            with patch("page_media.asyncio.get_running_loop", return_value=loop), patch(
                    "page_media.evaluate", side_effect=[(url, [800, 600])] + [(current, position)] * 4):
                result = await page_media.navigate(page, "tab", "next_short", lambda: None, tick)
            self.assertIn("unconfirmed", result)
            page.apply.assert_awaited_once_with("tab", "key", None, "DOWN")

    async def test_revoked_before_input(self):
        page = AsyncMock()
        def revoked():
            raise RuntimeError("Revoked")
        with patch("page_media.evaluate", return_value=(urlsplit("https://example.org"), [800, 600])):
            with self.assertRaisesRegex(RuntimeError, "Revoked"):
                await page_media.navigate(page, "tab", "scroll_up", revoked, AsyncMock())
        page.apply.assert_not_awaited()
