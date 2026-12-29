import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from dbus_next import Variant

import orbix
import portal
from notifications import Bridge
from server import Host


class Preferences(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.host = Host(Path(tmp.name), None, None)
        self.addCleanup(self.host.close)
        self.host.save({"a": "Phone", "b": "Phone"})

    async def test_token_rotation_and_revocation(self):
        host = self.host
        paths = set()
        for key in host.devices:
            host.set_approvals(key, {"mirror", "restore", "control"})
            self.assertIn("restore", host.load_approvals()[key])
            for profile, control, independent in [
                (None, False, False), (None, True, False), ("smooth", False, False),
                ("smooth", True, False), ("smooth", True, True)
            ]:
                source = portal.Portal(control, profile)
                source.independent = independent
                source.remember(host, key)
                path = source.restore_path
                paths.add(path)
                api = portal.REMOTE if control else portal.CAST
                caps = {"version": Variant("u", 2 if control else 4)}
                source.call = AsyncMock(return_value=SimpleNamespace(body=[caps]))
                self.assertEqual(set(await source.persistence(api)), {"persist_mode"})
                source.save_restore({"restore_token": Variant("s", "one")})
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
                self.assertEqual((await source.persistence(api))["restore_token"].value, "one")
                self.assertFalse(path.exists())
                source.save_restore({"restore_token": Variant("s", "two")})
                caps["version"] = Variant("u", 1 if control else 3)
                self.assertEqual(await source.persistence(api), {})
                self.assertEqual(path.read_text(), "two")
        self.assertEqual(len(paths), 10)
        host.set_approvals("a", {"mirror", "restore"})
        self.assertEqual(sum(p.exists() for p in paths), 5)
        host.revoke("b")
        self.assertFalse(any(p.exists() for p in paths))
        host.set_approvals("a", {"restore"})
        self.assertFalse(host.load_approvals())

    async def test_default_never_requests_persistence(self):
        source = portal.Portal(True)
        source.call = AsyncMock()
        self.assertFalse(await source.persistence(portal.REMOTE))
        source.call.assert_not_awaited()
        source.remember(self.host, "a")
        source.call.side_effect = RuntimeError()
        self.assertFalse(await source.persistence(portal.REMOTE))

    async def test_cancel_old_watcher(self):
        bridge = Bridge()
        entered = asyncio.Event()

        async def wait():
            entered.set()
            await asyncio.Future()

        with patch("notifications.MessageBus") as bus:
            bus.return_value.connect = AsyncMock(side_effect=wait)
            bridge.enable("a", True)
            worker = bridge.worker
            await asyncio.wait_for(entered.wait(), 2)
            bridge.close()
            bridge.plasma = "new owner"
            with self.assertRaises(asyncio.CancelledError):
                await worker
            self.assertEqual(bridge.plasma, "new owner")

    async def test_background_lifetime(self):
        done = asyncio.Event()
        orbix.background(done.wait())
        task, = orbix._pending
        done.set()
        await task
        self.assertNotIn(task, orbix._pending)
