import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

import audio
import continuity
import pages
import tabs

URL = "https://example.org/docs?q=a%20b"
VIDEO = "https://www.youtube.com/watch?v=abcdefghij1&list=123"
TOKEN = "12345678-1234-1234-1234-123456789abc"


class Links(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.book = continuity.Continuity(self.folder)
        self.host = SimpleNamespace(continuity=self.book, devices={"a", "b"}, keyboard=Mock(),
                                    focus_lock=asyncio.Lock())
        self.book.enabled.add("a")
        self.session = continuity.Session(self.host, "a", lambda: True)
        self.send = AsyncMock()

    def test_web_only(self):
        for value in ["file:///etc/hosts", "javascript:foo", "data:,x", "intent://foo", None,
                      "https://host\n", "http://x@a.com", "http://host:99999", "https://x\\evil",
                      "https://", URL * 100, "https://bad site", "http://user:password@site/"]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                continuity.link(value)
        self.assertEqual(continuity.link(URL), URL)

    def test_sync_replay_after_delete(self):
        self.book.change("a", "save", URL, TOKEN)
        self.book.change("a", "save", URL)
        self.assertEqual(self.book.get("a")["saved"], [URL])
        self.assertEqual(self.book.get("b")["saved"], [])
        self.book.change("a", "delete", URL)
        book = continuity.Continuity(self.folder)
        self.assertFalse(book.enabled)
        book.change("a", "save", URL, TOKEN)
        self.assertEqual(book.get("a")["saved"], [])
        self.assertEqual(book.path.stat().st_mode & 0o777, 0o600)

    def test_limits_and_unpair(self):
        for i in range(50):
            self.book.change("a", "save", URL + str(i))
        with self.assertRaises(ValueError):
            self.book.change("a", "save", URL)
        self.book.store("a", None)
        self.assertNotIn("a", self.book.enabled)
        self.assertNotIn(URL, self.book.path.read_text())

    def test_recent(self):
        self.book.change("a", "recent", URL)
        self.assertFalse(self.book.get("a")["recent"])
        self.book.change("a", "history", True)
        for i in range(22):
            self.book.change("a", "recent", URL + str(i))
        self.assertEqual(len(self.book.get("a")["recent"]), 20)
        self.book.change("a", "history", False)
        self.assertNotIn(URL, self.book.path.read_text())

    async def test_access(self):
        self.session.apps = lambda: False
        await self.session.run(dict(op="save", value=URL), self.send)
        with self.assertRaises(ValueError):
            await self.session.run(dict(op="tabs"), self.send)
        self.book.enabled.clear()
        with self.assertRaises(ValueError):
            await self.session.run(dict(op="list"), self.send)

    async def test_private_launch(self):
        self.book.change("a", "history", True)
        with patch("browse.shutil.which", return_value="brave"), patch("browse.start") as start:
            await self.session.run(dict(op="open", browser="brave", private=True, value=URL), self.send)
            self.assertEqual(start.call_args.args[0], ["brave", "--incognito", URL])
            self.assertNotIn(URL, self.book.path.read_text())
            with self.assertRaises(ValueError):
                await self.session.run(dict(op="open", browser="default", private=True, value=URL), self.send)
            start.assert_called_once()

    async def test_tab_reuse(self):
        self.session.targets = {"one": ("page", "Firefox", ("1", "firefox", "node"))}
        with patch("pages.resolve", return_value=("page", URL)), patch("browse.start") as launch:
            result = await self.session.run(dict(op="tab", value="one"), self.send)
            self.assertEqual(result["url"], URL)
            self.assertEqual(await self.session.open(URL, "default", False), "Existing tab selected")
            launch.assert_not_called()

    async def test_playback(self):
        bus, player = AsyncMock(), Mock(status="Playing")
        player.name = "test"
        bus.describe.return_value = player
        player.timeline.return_value = {"positionMs": 74903, "trackId": "one"}
        player.metadata.return_value = VIDEO
        bus.discover.return_value = [player]
        self.assertEqual(await continuity.watching(bus, True, lambda: True),
                         "https://www.youtube.com/watch?v=abcdefghij1&t=74s")
        bus.call.assert_awaited_once_with(player.owner, continuity.PATH, continuity.PLAYER, "Pause")
        for value in ["https://www.youtube.com.evil/watch?v=abcdefghij1", URL, None, "file:///video"]:
            player.metadata.return_value = value
            with self.assertRaises(ValueError):
                await continuity.watching(bus, True, lambda: True)
        player.metadata.return_value = VIDEO
        bus.discover.return_value = [player, player]
        with self.assertRaises(ValueError):
            await continuity.watching(bus, True, lambda: True)
        bus.call.assert_awaited_once()

    async def test_no_uncertain_close(self):
        target = ("YouTube", "Firefox", ("uid", "firefox", "node"))
        with patch("pages.inventory") as listing, patch("pages.resolve") as resolve:
            listing.return_value = {}
            await pages.close_site(self.host, VIDEO, lambda: True)
            listing.return_value = {"a": target, "b": target}
            with self.assertRaises(ValueError):
                await pages.close_site(self.host, VIDEO, lambda: True)
            resolve.assert_not_called()
            listing.return_value = {"a": target}
            resolve.return_value = ("YouTube", "https://www.youtube.com.evil/")
            with self.assertRaises(ValueError):
                await pages.close_site(self.host, VIDEO, lambda: True)
            resolve.return_value = ("YouTube", VIDEO)
            with patch("pages.caption", return_value="Changed"), self.assertRaises(ValueError):
                await pages.close_site(self.host, VIDEO, lambda: True)
            self.host.keyboard.press.assert_not_called()

    async def test_document_only(self):
        strip = tabs.Strip(None)
        node = ("app", "doc")
        strip.get = AsyncMock(side_effect=[[node], 95])
        strip.state = AsyncMock(return_value=True)
        with patch("tabs.call", return_value={"DocURL": URL}):
            self.assertEqual(await strip.location(("app", "frame")), URL)
        self.assertEqual(strip.get.await_count, 2)


class Sound(unittest.IsolatedAsyncioTestCase):
    async def test_stalled_receiver(self):
        source, reader = asyncio.StreamReader(), asyncio.StreamReader()
        writer = Mock(drain=AsyncMock())
        job = asyncio.create_task(audio.stream(source, reader, writer))
        try:
            for i in range(104):
                source.feed_data(bytes([i]) * audio.BLOCK)
                await asyncio.sleep(.001)
            self.assertEqual(writer.write.call_count, 4)
            reader.feed_data(b"++")
            await asyncio.sleep(.03)
            self.assertEqual([c.args[0][8] for c in writer.write.call_args_list[-2:]], [102, 103])
            reader.feed_data(b"!")
            with self.assertRaises(ValueError):
                await asyncio.wait_for(job, 1)
        finally:
            job.cancel()
            await asyncio.gather(job, return_exceptions=True)
