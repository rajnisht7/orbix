import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from dbus_next import Variant
from companion import Companion
from portal import Portal, window_stream


class Window(unittest.IsolatedAsyncioTestCase):
    def test_reject_mixed_selection(self):
        window = (35, {"source_type": Variant("u", 2)})
        for rows in ([], [(35, None)], [(35, {**window[1], "mapping_id": Variant("s", "HDMI-1")})],
                     [window, window], [window, (1, {})], [(0, window[1])],
                     [(True, window[1])], [(-1, window[1])], [(0xffffffff, window[1])]):
            with self.assertRaises(RuntimeError):
                window_stream(rows, "light")

    async def test_no_monitor_fallback(self):
        for control, sources in [(True, 3), (False, 1), (False, 0)]:
            source = Portal(control)
            source.window_quality = "smooth"
            source.properties = AsyncMock(return_value={"AvailableSourceTypes": Variant("u", sources)})
            source.request = AsyncMock()
            bus = Mock(connected=True, call=AsyncMock())
            with patch("portal.shutil.which", return_value="gst"), patch("portal.MessageBus") as factory:
                factory.return_value.connect = AsyncMock(return_value=bus)
                with self.assertRaisesRegex(RuntimeError, "compatible desktop portal"):
                    await source.start()
                await source.close()
                source.request.assert_not_called()
                bus.disconnect.assert_called_once()


class Access(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.target = Mock()
        bridge = SimpleNamespace(enabled={"a"}, sessions={"a": self.target})
        self.host = SimpleNamespace(devices={"a", "b"}, agents={"a", "b"}, notifications=bridge)
        self.hub = Companion(self.host)
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        with patch("companion.shutil.which", return_value="/usr/bin/false"):
            self.item = self.hub.share("a", "Codex", self.folder.name)

    def test_owner_limit_and_revocation(self):
        self.assertEqual(self.hub.request("b", dict(op="list")), {"rows": []})
        for op in ("get", "send", "answer", "stop"):
            with self.assertRaises(ValueError):
                self.hub.request("b", dict(op=op, id=self.item.id))
        with patch("companion.shutil.which", return_value="/usr/bin/false"):
            for _ in range(3):
                self.hub.share("b", "Claude Code", self.folder.name)
            with self.assertRaises(ValueError):
                self.hub.share("a", "Codex", self.folder.name)
        self.hub.close("a")
        self.assertEqual(len(self.hub.sessions), 3)
        self.assertFalse(self.hub.valid(self.item))
        self.host.agents.clear()
        with self.assertRaises(ValueError):
            self.hub.request("b", dict(op="list"))

    async def test_approval_payload_and_alert(self):
        item = self.item
        item.state = "Running"
        item.record("🔥" * 1800)
        item.diff = "🌿" * 1800
        for unsafe in ("a" * 1601, "echo \u202e", "x\x00"):
            self.assertIsNone(await item.ask(unsafe))
        question = "🔥" * 400
        task = asyncio.create_task(item.ask(question))
        await asyncio.sleep(0)
        data = item.detail()
        self.assertLess(len(json.dumps(data)), 16000)
        self.assertEqual(data["question"], question)
        self.assertNotIn(question, str(self.target.emit.call_args))
        self.target.emit.assert_called_once()
        item.command(dict(op="answer", revision=item.revision, text="deny", ticket=data["ticket"]))
        self.assertEqual(await task, "deny")

    async def test_reject_extra_grants(self):
        item = self.item
        item.thread = "one"
        item.write = AsyncMock()
        for changes in ({"threadId": "two"}, {"additionalPermissions": {"file": True}},
                        {"networkApprovalContext": {"host": "other"}}):
            params = dict(threadId="one", command="build")
            params.update(changes)
            await item.codex(dict(method="item/commandExecution/requestApproval", id=1, params=params))
            item.write.assert_awaited_with({"id": 1, "result": {"decision": "decline"}})
        self.assertIsNone(item.pending)

    async def test_replaced_project(self):
        item = self.item
        old = Path(self.folder.name) / "before"
        item.folder = old
        old.mkdir()
        with patch("asyncio.create_subprocess_exec") as launch:
            item.command(dict(op="send", text="hello", revision=0))
            await item.job
            self.assertEqual(item.state, "Failed")
            launch.assert_not_called()

    def test_message_limits(self):
        for text in (" ", "bad\x00", [], "火" * 801):
            with self.assertRaises(ValueError):
                self.item.command(dict(op="send", text=text, revision=0))
        self.assertIsNone(self.item.job)
