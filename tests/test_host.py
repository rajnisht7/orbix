import asyncio
import ssl
import threading
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, call, patch

from evdev import ecodes as e

from controls import Controls
from server import Host, read, send


class Pairing(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.approve = AsyncMock(return_value=True)
        self.controls = Mock()
        self.controls.apply.return_value = {"type": "state"}
        self.host = Host(self.folder, self.controls, self.approve)
        self.server = await asyncio.start_server(self.host.handle, "127.0.0.1", 0,
                                                 ssl=self.host.context, limit=1024)
        self.port = self.server.sockets[0].getsockname()[1]
        self.ticket = self.invite()

    def invite(self):
        return self.host.invite("127.0.0.1", self.port).split("|")[-1]

    async def asyncTearDown(self):
        self.server.close()
        self.host.close()
        await self.server.wait_closed()

    async def connect(self, token, channel="control", refresh=False):
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.load_verify_locations(cafile=str(self.folder / "identity.pem"))
        r, w = await asyncio.open_connection("127.0.0.1", self.port, ssl=context,
                                             server_hostname="Orbix")
        self.addCleanup(w.close)
        await send(w, {"token": token, "name": "Phone", "channel": channel, "refresh": refresh})
        return r, w

    async def rejected(self, token):
        reader, _ = await self.connect(token)
        self.assertEqual(await asyncio.wait_for(reader.read(1), 2), b"")

    async def test_viewer_typing_over_tls(self):
        reader, writer = await self.connect(self.ticket)
        await read(reader)
        main, digest = next(iter(self.host.sessions.items()))
        viewer = self.host.mirror
        self.host.keyboard.press = Mock()
        press = self.host.keyboard.press
        edit = {"type": "key", "text": "Hi! 7\b\t\n"}
        self.host.set_apps(digest, True)
        with patch.object(viewer, "task", Mock()), patch.object(viewer, "main", main), \
                patch.object(viewer, "owner", digest), patch.object(viewer, "control", True):
            for field, value in [("control", False), ("stopping", True), ("computer", True),
                                 ("owner", "other"), ("main", None), ("task", None)]:
                with patch.object(viewer, field, value):
                    await send(writer, edit)
                    self.assertEqual((await asyncio.wait_for(read(reader), 2))["type"], "error")
                    press.assert_not_called()
            self.host.set_apps(digest, False)
            await send(writer, edit)
            self.assertEqual((await asyncio.wait_for(read(reader), 2))["type"], "error")
            press.assert_not_called()
            self.host.set_apps(digest, True)
            for extended in (True, False):
                viewer.extended = extended
                await send(writer, edit)
                await send(writer, {"type": "state"})
                self.assertEqual((await asyncio.wait_for(read(reader), 2))["type"], "state")
                self.assertEqual([c.args[:2] for c in press.call_args_list],
                                 [("H", 4), ("I", 0), ("1", 4), ("SPACE", 0), ("7", 0),
                                  ("BACKSPACE", 0), ("TAB", 0), ("ENTER", 0)])
                press.reset_mock()

    def test_edit_validation_and_revocation(self):
        keyboard = self.host.keyboard
        keyboard.press = Mock()
        for invalid in ("", "hi\x00", "a" * 121, "abह", None, 3, []):
            with self.assertRaises(ValueError):
                keyboard.type_text(invalid, lambda: True)
        keyboard.press.assert_not_called()
        with self.assertRaises(ValueError):
            keyboard.type_text("hello", lambda: not keyboard.press.called)
        self.assertEqual(keyboard.press.call_count, 1)

    async def test_background_audio_revocation(self):
        from streams import Device

        reader, control = await self.connect(self.ticket)
        token = (await read(reader))["token"]
        device_id = next(iter(self.host.devices))
        pcm = asyncio.StreamReader()

        async def start(device):
            device.proc = Mock(stdout=pcm)

        self.host.streams.approve = AsyncMock(return_value=True)
        with patch.object(Device, "start", start), patch.object(Device, "close", AsyncMock()):
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            context.load_verify_locations(cafile=str(self.folder / "identity.pem"))
            audio, writer = await asyncio.open_connection("127.0.0.1", self.port, ssl=context,
                                                          server_hostname="Orbix")
            self.addCleanup(writer.close)
            await send(writer, dict(channel="stream", token=token, kind="listen", audio=2, background=True))
            self.assertTrue((await read(audio))["ready"])
            control.close()
            async with asyncio.timeout(2):
                while self.host.sessions:
                    await asyncio.sleep(.01)
            pcm.feed_data(b"x" * 1920)
            self.assertEqual((await asyncio.wait_for(audio.readexactly(1928), 2))[8:], b"x" * 1920)
            self.host.revoke(device_id)
            self.assertEqual(await asyncio.wait_for(audio.read(1), 2), b"")
            self.assertNotIn(device_id, self.host.devices)

    async def test_saved_pairing_after_host_restart_and_refresh(self):
        reader, _ = await self.connect(self.ticket)
        token = (await read(reader))["token"]
        pin = self.host.pin
        await self.asyncTearDown()
        self.host = Host(self.folder, self.controls, self.approve)
        self.server = await asyncio.start_server(self.host.handle, "127.0.0.1", 0,
                                                 ssl=self.host.context, limit=1024)
        self.port = self.server.sockets[0].getsockname()[1]
        self.assertEqual(pin, self.host.pin)
        saved = dict(self.host.devices)
        old, _ = await self.connect(token)
        self.assertEqual(await read(old), {"type": "ready"})
        self.approve.assert_awaited_once()
        new, _ = await self.connect(token, refresh=True)
        self.assertEqual(await read(new), {"type": "pending"})
        self.assertEqual(await read(new), {"type": "ready"})
        self.assertEqual(await asyncio.wait_for(old.read(1), 1), b"")
        self.assertEqual(self.approve.await_count, 2)
        self.assertEqual(self.host.devices, saved)

    async def test_denied_refresh_preserves_pairing(self):
        reader, _ = await self.connect(self.ticket)
        token = (await read(reader))["token"]
        self.approve.return_value = False
        failed, _ = await self.connect(token, refresh=True)
        self.assertEqual(await read(failed), {"type": "pending"})
        self.assertEqual(await read(failed), {"type": "denied"})
        new, _ = await self.connect(token)
        self.assertEqual(await read(new), {"type": "ready"})

    async def test_refresh_requires_saved_pairing(self):
        reader, _ = await self.connect(self.ticket, refresh=True)
        self.assertEqual(await read(reader), {"type": "unpaired"})
        self.approve.assert_not_awaited()

    async def test_refresh_cancel_duplicate_and_revocation(self):
        reader, _ = await self.connect(self.ticket)
        token = (await read(reader))["token"]
        gate = asyncio.Event()

        async def approve(name, address):
            await gate.wait()
            return True

        self.host.approve_refresh = approve
        pending, writer = await self.connect(token, refresh=True)
        self.assertEqual(await read(pending), {"type": "pending"})
        duplicate, _ = await self.connect(token, refresh=True)
        self.assertEqual(await read(duplicate), {"type": "busy"})
        writer.close()
        await writer.wait_closed()
        async with asyncio.timeout(2):
            while self.host.refreshing:
                await asyncio.sleep(.01)
        pending, _ = await self.connect(token, refresh=True)
        self.assertEqual(await read(pending), {"type": "pending"})
        self.host.revoke(next(iter(self.host.devices)))
        gate.set()
        self.assertEqual(await read(pending), {"type": "denied"})
        await self.rejected(token)

    async def test_agent_works_after_phone_disconnect(self):
        r, w = await self.connect(self.ticket)
        token = (await read(r))["token"]
        key = next(iter(self.host.devices))
        request = dict(type="automation", op="add", action="lock", text="lock later", delay=1, confirmed=True)
        await send(w, request)
        self.assertIn("Agent", (await read(r))["error"])
        self.host.set_agent(key, True)
        self.host.set_power(key, True)
        await send(w, request)
        reply = await read(r)
        self.assertEqual(reply["note"], "Task added")
        w.close()
        await w.wait_closed()
        await asyncio.wait_for(self.host.tasks.timers[reply["id"]], 3)
        self.controls.apply.assert_called_once_with({"type": "lock", "confirmed": True})
        r, w = await self.connect(token)
        await read(r)
        await send(w, {"type": "automation", "op": "history", "serial": 84})
        history = await read(r)
        self.assertEqual(history["serial"], 84)
        self.assertEqual(history["rows"][0]["state"], "completed")
        self.assertNotIn("owner", history["rows"][0])
        self.host.revoke(key)
        self.assertEqual(self.host.tasks.history(key), [])

    async def test_network_permission_and_unpaired_target(self):
        r, w = await self.connect(self.ticket)
        await read(r)
        key = next(iter(self.host.devices))
        with patch("radios.bluetooth", return_value=(True, [])) as scan:
            await send(w, {"type": "automation", "op": "bluetooth"})
            self.assertIn("Connections", (await read(r))["error"])
            scan.assert_not_called()
            self.host.set_network(key, True)
            await send(w, dict(type="automation", op="radio", action="bluetooth_connect",
                               value="Unknown", confirmed=True))
            reply = await read(r)
            task = self.host.tasks.timers.get(reply["id"])
            if task:
                await task
            await send(w, dict(type="automation", op="result", id=reply["id"]))
            result = await read(r)
            self.assertEqual(result["state"], "failed")
            self.assertIn("No unique match", result["reason"])

    async def test_pointer_while_state_is_blocked(self):
        started, release, moved = threading.Event(), threading.Event(), asyncio.Event()
        loop = asyncio.get_running_loop()

        def apply(msg):
            if msg["type"] == "state":
                started.set()
                release.wait(3)
                return {"type": "state"}
            loop.call_soon_threadsafe(moved.set)

        self.controls.apply.side_effect = apply
        r, w = await self.connect(self.ticket)
        await read(r)
        await send(w, {"type": "state"})
        self.assertTrue(await asyncio.to_thread(started.wait, 1))
        try:
            await send(w, {"type": "move", "x": 3})
            await asyncio.wait_for(moved.wait(), 1)
        finally:
            release.set()
        self.assertEqual(await read(r), {"type": "state"})

    async def test_power_is_opt_in_and_revocable(self):
        r, w = await self.connect(self.ticket)
        await read(r)
        key = next(iter(self.host.devices))
        request = {"type": "shutdown", "confirmed": True}
        await send(w, request)
        self.assertEqual((await read(r))["type"], "error")
        self.controls.apply.assert_not_called()
        self.host.set_power(key, True)
        restored = Host(self.folder, self.controls, self.approve)
        self.assertIn(key, restored.power)
        await send(w, {"type": "stats"})
        stats = await read(r)
        self.assertTrue(stats["power"])
        self.assertIn("ram", stats)
        await send(w, request)
        await read(r)
        self.controls.apply.assert_called_once_with(request)
        self.host.set_power(key, False)
        await send(w, request)
        self.assertEqual((await read(r))["type"], "error")
        self.host.set_power(key, True)
        self.host.revoke(key)
        self.assertNotIn(key, self.host.power)

    async def test_clipboard_access(self):
        r, w = await self.connect(self.ticket)
        token = (await read(r))["token"]
        key = next(iter(self.host.devices))
        denied, _ = await self.connect(token, "clipboard")
        self.assertEqual((await read(denied))["type"], "error")
        self.host.set_sharing(key, True)
        clip, stream = await self.connect(token, "clipboard")
        self.assertEqual((await read(clip))["type"], "ready")
        self.host.set_sharing(key, False)
        self.assertEqual(await asyncio.wait_for(clip.read(1), 2), b"")
        await send(w, {"type": "stats"})
        self.assertFalse((await read(r))["sharing"])

    async def test_sync_switch(self):
        reader, writer = await self.connect(self.ticket)
        await read(reader)
        digest = next(iter(self.host.devices))
        command = {"type": "sync", "enabled": True}
        await send(writer, command)
        self.assertEqual((await read(reader))["type"], "error")
        self.host.set_sharing(digest, True)
        await send(writer, command)
        response = await read(reader)
        self.assertTrue(response["sync"])
        self.assertEqual(response["preview"], "")
        self.host.set_sync(digest, False)
        await send(writer, {"type": "stats"})
        self.assertFalse((await read(reader))["sync"])
        self.host.set_sync(digest, True)
        self.host.revoke(digest)
        self.assertFalse(self.host.syncing)

    async def test_clipboard_invalid_size(self):
        r, w = await self.connect(self.ticket)
        token = (await read(r))["token"]
        self.host.set_sharing(next(iter(self.host.devices)), True)
        clip, stream = await self.connect(token, "clipboard")
        await read(clip)
        await send(stream, {"type": "put", "kind": "image", "size": 999999999})
        self.assertEqual((await read(clip))["type"], "error")

    async def test_expired(self):
        self.host.expires = 0
        await self.rejected(self.ticket)
        self.approve.assert_not_awaited()

    async def test_new_invite_invalidates_old(self):
        self.invite()
        await self.rejected(self.ticket)

    async def test_denial_consumes_invite(self):
        self.approve.return_value = False
        await self.rejected(self.ticket)
        await self.rejected(self.ticket)
        self.approve.assert_awaited_once()

    async def test_revoke_active_sessions(self):
        r, w = await self.connect(self.ticket)
        token = (await read(r))["token"]
        self.assertNotEqual(self.ticket, token)
        second, _ = await self.connect(token)
        self.assertEqual(await read(second), {"type": "ready"})
        self.host.revoke(next(iter(self.host.devices)))
        for stream in (r, second):
            self.assertEqual(await asyncio.wait_for(stream.read(1), 2), b"")
        await self.rejected(token)
        self.assertEqual(self.host.file.read_text(), "{}")

    async def test_shutdown(self):
        r, w = await self.connect(self.ticket)
        await read(r)
        self.host.close()
        self.assertEqual(await asyncio.wait_for(r.read(1), 2), b"")

    async def test_persistence(self):
        r, _ = await self.connect(self.ticket)
        token = (await read(r))["token"]
        self.assertNotIn(token, self.host.file.read_text())
        restored = Host(self.folder, self.controls, self.approve)
        self.assertEqual(restored.pin, self.host.pin)
        self.assertEqual(restored.devices, self.host.devices)

    async def test_bad_payload(self):
        r, w = await self.connect(self.ticket)
        await read(r)
        w.write(b"[]\n")
        self.assertEqual(await asyncio.wait_for(r.read(1), 2), b"")
        self.controls.apply.assert_not_called()

    async def test_action_failure_preserves_session(self):
        self.controls.apply.side_effect = [PermissionError(), {"type": "state"}]
        r, w = await self.connect(self.ticket)
        await read(r)
        await send(w, {"type": "move"})
        self.assertEqual(await read(r), {"type": "error", "action": "move"})
        await send(w, {"type": "state"})
        self.assertEqual(await read(r), {"type": "state"})


class Actions(unittest.TestCase):
    def setUp(self):
        self.controls = Controls()
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.controls.light.root = Path(temporary.name)
        self.controls.light.override = None
        self.controls.light.plasma = False

    @patch("controls.run", side_effect=["Volume: 0.57 [MUTED]", FileNotFoundError(), "intel,backlight,82,41%,200"])
    def test_state(self, run):
        self.assertEqual(self.controls.state(), {"type": "state", "volume": 57,
                                                "muted": True, "brightness": 41})

    @patch("controls.run", side_effect=FileNotFoundError())
    def test_missing_tools(self, run):
        self.assertEqual(self.controls.state(), {"type": "state"})

    @patch("controls.run")
    def test_commands(self, run):
        with patch.object(self.controls, "state"), patch.object(self.controls.light, "set") as set_light:
            self.controls.apply({"type": "brightness", "value": 0})
            self.controls.apply({"type": "volume", "value": 100})
            self.controls.apply({"type": "mute"})
        set_light.assert_called_once_with(0)
        self.assertEqual(run.call_args_list, [
            call("wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", "100%"),
            call("wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "toggle")])

    def test_validation(self):
        for value in (-1, 101, True, 1.2, "90", None):
            with self.assertRaises(ValueError):
                self.controls.apply({"type": "volume", "value": value})
        for msg in ({"type": "move", "x": 3000}, {"type": "unknown"}, {}):
            with self.assertRaises(ValueError):
                self.controls.apply(msg)

    @patch("evdev.UInput")
    def test_missing_uinput(self, factory):
        from evdev.uinput import UInputError
        factory.side_effect = UInputError("missing")
        with self.assertRaises(OSError):
            self.controls.open_mouse()
        self.assertIsNone(self.controls.mouse)

    @patch("evdev.UInput")
    def test_single_axis_motion(self, factory):
        self.controls.apply({"type": "move", "x": 0, "y": 0})
        self.controls.apply({"type": "move", "x": 1, "y": 0})
        self.controls.apply({"type": "move", "x": 0, "y": -2})
        mouse = factory.return_value
        self.assertEqual(mouse.write.call_args_list, [
            call(e.EV_REL, e.REL_X, 1), call(e.EV_REL, e.REL_Y, -2)])
        self.assertEqual(mouse.syn.call_count, 2)

    @patch("evdev.UInput")
    def test_pointer(self, factory):
        mouse = factory.return_value
        for name in ("move", "scroll", "left", "right"):
            self.controls.apply({"type": name, "x": 7, "y": -4})
        factory.assert_called_once()
        self.assertEqual(mouse.write.call_args_list, [
            call(e.EV_REL, e.REL_X, 7), call(e.EV_REL, e.REL_Y, -4),
            call(e.EV_REL, e.REL_WHEEL, -4),
            call(e.EV_KEY, e.BTN_LEFT, 1), call(e.EV_KEY, e.BTN_LEFT, 0),
            call(e.EV_KEY, e.BTN_RIGHT, 1), call(e.EV_KEY, e.BTN_RIGHT, 0)])
        self.assertEqual(mouse.syn.call_count, 6)
