import unittest
from unittest.mock import AsyncMock, Mock, patch
from dbus_next import Variant

import tabs


class BrowserStrip(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.active = "/first"
        self.actions = []
        self.bus = Mock()
        self.bus.connect = AsyncMock(return_value=self.bus)
        self.bus.call = AsyncMock(side_effect=self.call)
        self.factory = patch("tabs.MessageBus", return_value=self.bus)
        self.factory.start()
        self.addCleanup(self.factory.stop)

    async def call(self, msg):
        path = msg.path
        method = msg.member
        if method == "GetAddress":
            data = "unix:path=/test"
        elif method == "GetChildren":
            tree = {tabs.ROOT[1]: ["/app"], "/app": ["/window"], "/window": ["/web", "/strip"],
                    "/strip": ["/first", "/second"]}
            data = [[":1.5", child] for child in tree[path]]
        elif method == "GetRole":
            data = {"/window": tabs.FRAME, "/web": 95, "/strip": tabs.STRIP,
                    "/first": tabs.TAB, "/second": tabs.TAB}[path]
        elif method == "GetState":
            data = [tabs.ACTIVE if path == "/window" else tabs.SELECTED if path == self.active else 0, 0]
        elif method == "Get":
            data = Variant("s", {"/window": "Example", "/first": "One", "/second": "Two"}[path])
        elif method == "SelectChild":
            data = False
        elif method == "GetActions":
            data = [["close", "", ""], ["click", "", ""]]
        elif method == "DoAction":
            self.actions.append((path, msg.body))
            self.active = path
            data = True
        else:
            raise AssertionError(method)
        return Mock(body=[data], message_type=tabs.MessageType.METHOD_RETURN)

    async def test_list_and_select(self):
        rows = await tabs.query("Example - Firefox", None, lambda: True)
        self.assertEqual([item[:3] for item in rows], [("One", 1, True), ("Two", 2, False)])
        self.assertTrue(await tabs.query("Example", rows[1][-1], lambda: True))
        self.assertEqual(self.actions, [("/second", [1])])
        self.assertEqual(self.bus.disconnect.call_count, 4)

    async def test_no_web_content(self):
        await tabs.query("Example", None, lambda: True)
        for args in self.bus.call.await_args_list:
            msg = args.args[0]
            if msg.path == "/web":
                self.assertEqual(msg.member, "GetRole")

    async def test_no_stale_activation(self):
        self.assertFalse(await tabs.query("Example", (":1.5", "/closed"), lambda: True))
        self.assertFalse(await tabs.query("Example", (":1.5", "/second"), lambda: False))
        self.assertFalse(await tabs.query("Other", (":1.5", "/second"), lambda: True))
        self.assertEqual(self.actions, [])

    async def test_no_accessibility_bus(self):
        self.bus.connect.side_effect = OSError
        self.assertEqual(await tabs.query("Example", None, lambda: True), [])
        self.assertFalse(await tabs.query("Example", (":1.5", "/second"), lambda: True))
