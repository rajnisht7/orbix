import asyncio
import hashlib
from pathlib import Path
import secrets
import ssl
import tempfile
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

from server import Host, REQUESTS, read, send


class Approvals(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.host = Host(self.folder, None, AsyncMock(return_value=False))
        self.host.streams.approve = AsyncMock(return_value=False)
        self.host.mirror.approve = AsyncMock(return_value=None)
        self.tokens = [secrets.token_urlsafe(32) for _ in range(2)]
        self.key, self.other = [hashlib.sha256(t.encode()).hexdigest() for t in self.tokens]
        self.host.save({self.key: "Phone", self.other: "Phone"})
        self.server = await asyncio.start_server(self.host.handle, "127.0.0.1", 0, ssl=self.host.context)
        self.writers = []
        self.readers = []

    async def asyncTearDown(self):
        self.server.close()
        self.host.close()
        for writer in self.writers:
            writer.close()
        await asyncio.wait_for(self.server.wait_closed(), 3)
        async with asyncio.timeout(3):
            while self.host.clients:
                await asyncio.sleep(.01)

    async def connect(self, phone=0, **hello):
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.load_verify_locations(cafile=str(self.folder / "identity.pem"))
        reader, writer = await asyncio.open_connection("127.0.0.1", self.server.sockets[0].getsockname()[1], ssl=ctx)
        self.writers.append(writer)
        self.readers.append(reader)
        await send(writer, dict(token=self.tokens[phone], **hello))
        return await asyncio.wait_for(read(reader), 3)

    async def test_chat_catalog_is_per_phone(self):
        host = self.host
        host.set_apps(self.key, True)
        host.set_sharing(self.key, True)
        host.set_approvals(self.key, {"mirror"})
        writer = SimpleNamespace(is_closing=lambda: False)
        with patch("server.send", new_callable=AsyncMock) as sent, patch.object(host.tasks, "capabilities") as read_catalog:
            for owner in (self.key, self.other):
                await host.automation(owner, dict(op="capabilities", chat=True), writer)
                catalog = sent.await_args.args[1]["catalog"]
                self.assertEqual(set(catalog), {"permissions"})
                grants = catalog["permissions"]
                self.assertFalse(grants["agent"])
                self.assertEqual(grants["appsAndKeyboard"], owner == self.key)
                self.assertEqual(grants["clipboard"], owner == self.key)
                self.assertEqual(grants["autoApproved"], ["mirror"] if owner == self.key else [])
            read_catalog.assert_not_awaited()
            host.set_agent(self.key, True)
            read_catalog.return_value = {"tools": {"volume": "0..100"}}
            await host.automation(self.key, dict(op="capabilities", chat=True), writer)
            self.assertIn("volume", sent.await_args.args[1]["catalog"]["tools"])
            host.set_agent(self.key, False)
            await host.automation(self.key, dict(op="add", action="volume", value="25", confirmed=True), writer)
            self.assertIn("Enable Agent", sent.await_args.args[1]["error"])
            self.assertFalse(host.tasks.jobs)

    async def test_restart_and_unpair(self):
        h = self.host
        h.set_approvals(self.key, REQUESTS | {"control"})
        self.assertEqual(Host(self.folder, None, None).approvals, h.approvals)
        h.revoke(self.key)
        self.assertFalse(h.approvals)
        self.assertFalse(h.load_approvals())
        with self.assertRaises(ValueError):
            h.set_approvals(self.key, REQUESTS)
        self.assertEqual(await self.connect(refresh=True), {"type": "unpaired"})

    async def test_invalid_file_and_write_failure(self):
        h = self.host
        for raw in ("not json", "[]", '{"unknown":["mic"]}', '{"%s":["control"]}' % self.key):
            h.policy.write_text(raw)
            self.assertFalse(h.load_approvals())
        with patch("server.os.replace", side_effect=OSError), self.assertRaises(OSError):
            h.set_approvals(self.key, REQUESTS)
        self.assertFalse(h.approvals)

    async def test_refresh_only_for_selected_phone(self):
        self.host.set_approvals(self.key, REQUESTS)
        self.assertEqual(await self.connect(), {"type": "ready"})
        self.assertEqual(await self.connect(refresh=True), {"type": "ready"})
        self.host.approve.assert_not_awaited()
        self.assertEqual(await self.connect(1, refresh=True), {"type": "pending"})
        self.assertEqual(await asyncio.wait_for(read(self.readers[-1]), 3), {"type": "denied"})
        self.host.approve.assert_awaited_once()

    async def test_streams_and_isolation(self):
        h = self.host
        h.set_approvals(self.key, REQUESTS)
        self.assertIn("error", await self.connect(channel="stream", kind="camera"))
        await self.connect()
        await self.connect(1)
        self.assertIn("error", await self.connect(1, channel="stream", kind="mic"))
        async with asyncio.timeout(2):
            while h.streams.active:
                await asyncio.sleep(.01)

        async def hold(*args):
            await asyncio.Future()

        with patch("streams.Device.start", new_callable=AsyncMock), patch("streams.Device.run", hold):
            for kind in ("listen", "mic", "camera"):
                self.assertTrue((await self.connect(channel="stream", kind=kind))["ready"])
                self.assertEqual(h.streams.owners[kind], self.key)
            h.streams.approve.assert_awaited_once()
            self.assertIn("error", await self.connect(channel="stream", kind="camera"))
            h.set_approvals(self.key, REQUESTS - {"mic"})
            async with asyncio.timeout(2):
                while "mic" in h.streams.active:
                    await asyncio.sleep(.01)
            self.assertEqual(h.streams.ready, {"camera", "listen"})
            h.revoke(self.key)
            async with asyncio.timeout(2):
                while h.streams.active:
                    await asyncio.sleep(.01)
            self.assertFalse(h.streams.owners)

    async def test_background_stop_after_disconnect(self):
        h = self.host
        h.set_approvals(self.key, {"listen"})
        await self.connect()
        main = self.writers[-1]

        async def start(device):
            device.proc = SimpleNamespace(stdout=asyncio.StreamReader())

        async def play(*args):
            await asyncio.Future()

        with patch("streams.Device.start", start), patch("streams.Device.close", new_callable=AsyncMock), \
                patch("streams.audio.stream", play):
            result = await self.connect(channel="stream", kind="listen", audio=2, background=True)
            self.assertTrue(result["ready"])
            main.close()
            async with asyncio.timeout(2):
                while h.sessions:
                    await asyncio.sleep(.01)
                self.assertEqual(h.streams.owners, {"listen": self.key})
                h.set_approvals(self.key, set())
                while h.streams.active:
                    await asyncio.sleep(.01)
            self.assertIsNone(h.streams.listener)

    async def test_invitation_still_needs_approval(self):
        self.host.set_approvals(self.key, REQUESTS)
        self.tokens.append(self.host.invite("127.0.0.1", 4000).split("|")[-1])
        with self.assertRaises(EOFError):
            await self.connect(2, name="Phone")
        self.host.approve.assert_awaited_once()
        self.assertEqual(len(self.host.devices), 2)

    async def test_remember_computer_then_revoke(self):
        h = self.host
        await self.connect()
        h.set_agent(self.key, True)
        h.set_apps(self.key, True)
        h.set_approvals(self.key, {"listen"})
        h.mirror.approve.return_value = "remember"

        async def hold(*args):
            await asyncio.Future()

        async def stopped():
            async with asyncio.timeout(2):
                while h.mirror.task:
                    await asyncio.sleep(.01)

        with patch("mirror.screen", return_value=SimpleNamespace(start=AsyncMock(), close=AsyncMock())), \
                patch("computer.serve", side_effect=hold):
            self.assertTrue((await self.connect(channel="computer", rounds=33))["computer"])
            self.assertEqual(h.load_approvals()[self.key], {"listen", "computer"})
            h.mirror.stop()
            await stopped()
            h.mirror.approve.return_value = False
            self.assertTrue((await self.connect(channel="computer", rounds=13))["control"])
            h.mirror.approve.assert_awaited_once()
            h.set_approvals(self.key, {"listen"})
            await stopped()
            self.assertIn("declined", (await self.connect(channel="computer"))["error"])
            self.assertEqual(h.mirror.approve.await_count, 2)

    async def test_computer_grant_is_scoped(self):
        h = self.host
        await self.connect()
        await self.connect(1)
        h.set_approvals(self.key, {"computer"})
        self.assertIn("Enable Agent", (await self.connect(channel="computer"))["error"])
        h.set_agent(self.key, True)
        self.assertIn("Enable Agent", (await self.connect(channel="computer"))["error"])
        h.set_agent(self.other, True)
        h.set_apps(self.other, True)
        self.assertIn("declined", (await self.connect(1, channel="computer"))["error"])
        self.assertIn("declined", (await self.connect(channel="mirror"))["error"])
        self.assertIn("unavailable", (await self.connect(channel="computer_tab", thread="b"*32))["error"])
        self.assertEqual(h.mirror.approve.await_count, 2)
        h.revoke(self.key)
        self.assertNotIn(self.key, h.load_approvals())

    async def test_mirror_modes(self):
        h = self.host
        await self.connect()
        for control in (False, True):
            h.set_approvals(self.key, REQUESTS | ({"control", "restore"} if control else set()))
            source = SimpleNamespace(start=AsyncMock(), close=AsyncMock(), control=control, remember=Mock())
            with patch("mirror.screen", return_value=source) as capture:
                self.assertIs((await self.connect(channel="mirror"))["control"], control)
                capture.assert_called_once_with(control)
                if control:
                    source.remember.assert_called_once_with(h, self.key)
                else:
                    source.remember.assert_not_called()
                self.assertIs(h.mirror.control, control)
                h.set_approvals(self.key, {"mirror"} if control else set())
                async with asyncio.timeout(2):
                    while h.mirror.task:
                        await asyncio.sleep(.01)
                source.close.assert_awaited_once()
                self.assertIsNone(h.mirror.owner)
        h.mirror.approve.assert_not_awaited()

    async def test_window_remember_and_revoke(self):
        host = self.host
        await self.connect()
        await self.connect(1)
        host.set_approvals(self.key, {"mirror", "control"})
        host.mirror.approve.return_value = "remember"

        async def stopped():
            async with asyncio.timeout(2):
                while host.mirror.task:
                    await asyncio.sleep(.01)

        with patch("portal.Portal.start", new_callable=AsyncMock):
            for attempt in range(2):
                reply = await self.connect(channel="window", profile="smooth")
                self.assertEqual(reply, dict(window="smooth", control=False, live=True))
                self.assertEqual(host.load_approvals()[self.key], {"mirror", "window", "control"})
                host.mirror.approve.assert_awaited_once()
                if not attempt:
                    self.writers[-1].close()
                else:
                    host.set_approvals(self.key, {"window"})
                    self.assertFalse(host.mirror.stopping)
                    host.set_approvals(self.key, ())
                await stopped()
            host.set_approvals(self.key, {"window"})
            host.mirror.approve.return_value = None
            self.assertIn("declined", (await self.connect(1, channel="window", profile="light"))["error"])
            await stopped()
            self.assertIn("declined", (await self.connect(channel="mirror"))["error"])
            await stopped()
            self.assertIn("error", await self.connect(channel="surface", surface="monitor", profile="smooth"))
            self.assertEqual(host.mirror.approve.await_count, 3)
            host.revoke(self.key)
            self.assertFalse(host.load_approvals())

    async def test_browser_surface_over_tls(self):
        from aiohttp import ClientSession, WSServerHandshakeError

        host = self.host
        await self.connect()
        host.set_approvals(self.key, {"window"})
        urls = asyncio.Queue()
        loop = asyncio.get_running_loop()

        def launch(url):
            loop.call_soon_threadsafe(urls.put_nowait, url)
            return True

        with patch("webbrowser.open_new_tab", launch), patch("mirror.screen") as desktop:
            async with ClientSession() as browser:
                for kind in ("browser", "window"):
                    start = asyncio.create_task(self.connect(channel="surface", surface=kind, profile="smooth"))
                    base, key = (await asyncio.wait_for(urls.get(), 2)).split("/#")
                    url = base + "/frame/" + key
                    async with browser.get(base) as page:
                        self.assertNotIn(key, await page.text())
                        self.assertEqual(page.headers["Cache-Control"], "no-store")
                    for target, origin in [(url, "https://example.org"), (url + "a", base)]:
                        with self.assertRaises(WSServerHandshakeError):
                            await browser.ws_connect(target, origin=origin)
                    async with browser.ws_connect(url, origin=base) as ws:
                        with self.assertRaises(WSServerHandshakeError):
                            await browser.ws_connect(url, origin=base)
                        frame = b"\xff\xd8" + kind.encode() + b"\xff\xd9"
                        await ws.send_bytes(frame)
                        self.assertEqual(await ws.receive_str(), "ok")
                        self.assertEqual(await start, dict(live=True, control=False, window="smooth", surface=kind))
                        reader = self.readers[-1]
                        self.assertEqual(await read(reader), {"size": len(frame)})
                        self.assertEqual(await reader.readexactly(len(frame)), frame)
                        host.mirror.stop()
                        await asyncio.wait_for(ws.receive(), 2)
                        self.assertTrue(ws.closed)
                    async with asyncio.timeout(3):
                        while host.mirror.task:
                            await asyncio.sleep(.01)
            desktop.assert_not_called()
            host.mirror.approve.assert_not_awaited()
