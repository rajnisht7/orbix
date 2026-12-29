import asyncio
from datetime import datetime
import hashlib
import json
from pathlib import Path
import ssl
import tempfile
import unittest
from unittest.mock import Mock, patch

from notifications import Bridge
from routines import Routines
from server import Host, send, read


class AutomationBridge(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.host = Host(self.folder, Mock(), None)
        self.addCleanup(self.host.close)
        self.token = "a"*43
        self.owner = hashlib.sha256(self.token.encode()).hexdigest()
        self.host.devices = {self.owner: "Phone", "other": "Tablet"}
        self.host.set_agent(self.owner, True)
        self.host.set_apps(self.owner, True)
        self.store = self.host.routines
        self.base = dict(op="routine_save", confirmed=True, name="Focus", action="volume", value="20")

    def save(self, **extra):
        self.store.handle(self.owner, dict(self.base, **extra))
        row, = self.store.handle(self.owner, {"op": "routine_list"})
        return row

    async def test_daily(self):
        self.save(at="09:10")
        moment = datetime(2026, 11, 1, 9, 10)
        self.host.controls.apply.return_value = {"volume": 20}
        self.store.tick(moment)
        self.store.tick(moment)
        await asyncio.gather(*self.host.tasks.timers.values())
        self.store = Routines(self.host.tasks, self.folder)
        self.store.tick(moment)
        self.host.controls.apply.assert_called_once()
        self.host.set_agent(self.owner, False)
        self.store.tick(moment.replace(day=2))
        self.assertIn("Enable Agent", next(iter(self.store.rows.values()))["last"])
        self.assertEqual(len(self.host.tasks.jobs), 1)
        self.host.revoke(self.owner)
        self.assertFalse(Routines(self.host.tasks, self.folder).rows)

    async def test_scope_and_revision(self):
        row = self.save(delay=60)
        run = dict(row, op="routine_run", confirmed=True)
        with self.assertRaises(ValueError):
            self.store.handle("other", run)
        self.store.handle(self.owner, run)
        with self.assertRaisesRegex(ValueError, "already active"):
            self.store.handle(self.owner, run)
        self.store.handle(self.owner, dict(run, op="routine_save", name="Updated"))
        with self.assertRaisesRegex(ValueError, "changed"):
            self.store.handle(self.owner, dict(run, op="routine_delete"))

    async def test_reject_invalid(self):
        for extra in [dict(at="24:00"), dict(at="09:01", delay=10), dict(confirmed=False),
                      dict(at="09:01", action="key", value="UP"), dict(trigger="bad"),
                      dict(action="browse", value="brave|private|site|youtube"),
                      dict(action="app_action", value="Demo|;rm")]:
            with self.assertRaises(ValueError, msg=str(extra)):
                self.save(**extra)
        self.assertFalse(self.store.rows)

    async def test_event(self):
        row = self.save(trigger="charging")
        self.host.controls.apply.return_value = {"volume": 20}
        with patch("events.wait") as event:
            key = self.store.handle(self.owner, dict(row, op="routine_run", confirmed=True))
            await self.host.tasks.timers[key]
            event.assert_awaited_once()
            self.assertEqual(self.host.tasks.jobs[0]["state"], "completed")

    async def test_desktop_action(self):
        path = self.folder / "editor.desktop"
        marker = self.folder / "selected"
        path.write_text("[Desktop Entry]\nType=Application\nName=Editor\nExec=/bin/true\n"
                        "Actions=NewWindow;\n[Desktop Action NewWindow]\nName=New window\n"
                        f'Exec=/usr/bin/touch "{marker}"\n')
        with patch("tasks.installed", return_value=[("Editor", "editor", path)]):
            self.host.tasks.submit(self.owner, dict(action="app_action", value="Editor|NewWindow", confirmed=True))
            await asyncio.gather(*self.host.tasks.timers.values())
            self.assertEqual(self.host.tasks.jobs[0]["state"], "completed")
            async with asyncio.timeout(3):
                while not marker.exists():
                    await asyncio.sleep(.02)

    async def test_browser_fallback(self):
        from tasks import open_default
        url = "https://www.youtube.com/"
        missing = FileNotFoundError(2, "missing", "xdg-open")
        with patch("tasks.subprocess.run", side_effect=[missing, None]) as launch:
            self.assertIn("GIO", open_default(url, lambda: True))
            self.assertEqual(launch.call_args.args[0], ["gio", "open", url])
        with patch("tasks.subprocess.run", side_effect=missing) as launch:
            with self.assertRaises(ValueError):
                open_default(url, Mock(side_effect=[True, ValueError("revoked")]))
            self.assertEqual(launch.call_count, 1)

    async def test_uncertain_launch_never_replays(self):
        with patch("tasks.installed", return_value=[("App","id","path")]), \
                patch("tasks.launch", side_effect=TimeoutError), patch("app_actions.controls") as fallback:
            self.host.tasks.submit(self.owner, dict(action="launch", value="App", confirmed=True))
            await asyncio.gather(*self.host.tasks.timers.values())
            self.assertEqual(self.host.tasks.jobs[0]["state"], "failed")
            fallback.assert_not_called()

    async def test_tls_bridge(self):
        server = await asyncio.start_server(self.host.handle, "127.0.0.1", 0, ssl=self.host.context)
        self.addCleanup(server.close)
        context = ssl.create_default_context(cafile=str(self.folder / "identity.pem"))
        context.check_hostname = False

        async def connect():
            reader, writer = await asyncio.open_connection("127.0.0.1", server.sockets[0].getsockname()[1], ssl=context)
            self.addCleanup(writer.close)
            await send(writer, dict(channel="notifications", token=self.token))
            return reader, writer

        async with asyncio.timeout(5):
            reader, writer = await connect()
            self.assertEqual(await read(reader), {"op":"denied"})
            bridge = self.host.notifications
            bridge.enabled.add(self.owner)
            reader, writer = await connect()
            self.assertEqual(await read(reader), {"op":"ready"})
            await send(writer, dict(op="post", app="Test", id="b"*32, title="Chat", body="Hello", reply=True))
            self.assertEqual(await read(reader), {"op": "denied"})
            self.assertFalse(await reader.read())
            reader, writer = await connect()
            self.assertEqual(await read(reader), {"op": "ready"})
            await send(writer, dict(op="ping"))
            self.assertEqual(await read(reader), {"op": "pong"})
            bridge.poll("", False)
            bridge.notify([9,"Test",0,"","Desktop","Hi",["inline-reply","Reply"],{},0])
            msg = await read(reader)
            await send(writer, dict(op="reply", id=msg["id"], text="Back"))
            self.assertEqual(await read(reader), dict(op="remove", id=msg["id"]))
            self.assertEqual(json.loads(bridge.poll("",False))["text"], "Back")
            bridge.poll(msg["id"], True)
            self.assertEqual(await read(reader), dict(op="result",ok=True))
            bridge.notify([10,"Test",0,"","Desktop","Hi",["done","Done"],{},0])
            alert = await read(reader)
            await send(writer, dict(op="action", id=alert["id"], action="done"))
            self.assertEqual(await read(reader), dict(op="remove", id=alert["id"]))
            self.assertEqual(json.loads(bridge.poll("", False))["action"], "done")
            bridge.enable(self.owner, False)
            self.assertFalse(await reader.read())
            self.assertFalse(bridge.sessions)
