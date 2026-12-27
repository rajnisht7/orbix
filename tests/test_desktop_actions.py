import asyncio
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

import desktop_actions as desktop
from private_tab import Sessions
from tasks import Tasks, plan
from windows import x11, xprop_rows


class DesktopActions(IsolatedAsyncioTestCase):
    def setUp(self):
        self.host = SimpleNamespace(focus_lock=asyncio.Lock(), keyboard=Mock(), controls=Mock())
        self.allowed = Mock(return_value=True)
        self.window = ("Document", "Editor", "id", True)

    async def run_action(self, name, value):
        return await desktop.execute(self.host, name, value, self.allowed)

    def test_active_id_with_trailing_zero(self):
        listing = "0x00600024 0 xmessage.Xmessage host Bravo"
        for suffix in ("", ", 0x0"):
            prop = "_NET_ACTIVE_WINDOW(WINDOW): window id # 0x600024" + suffix
            with patch("windows.subprocess.check_output", side_effect=[listing, prop]):
                self.assertTrue(x11()[0][3])

    def test_last_window_closed(self):
        missing = "_NET_CLIENT_LIST:  not found."
        with patch("windows.properties", side_effect=[missing, "_NET_SUPPORTED(ATOM) = _NET_CLIENT_LIST"]):
            self.assertEqual(xprop_rows(0), [])
        with patch("windows.properties", return_value=missing), self.assertRaises(OSError):
            xprop_rows(None)
        with patch("windows.properties", side_effect=[missing, "_NET_CLIENT_LIST_STACKING"]), self.assertRaises(OSError):
            xprop_rows(0)

    def test_invalid_inputs(self):
        for action, value in [("scroll", "0"), ("scroll", "-11"), ("click", "middle"),
                              ("hotkey", "CTRL+CTRL+A"), ("hotkey", "CTRL+unknown"),
                              ("move_pointer", "2049,0"), ("move_pointer", "10"),
                              ("close_window", ""), ("private_window", "destroy"),
                              ("clipboard_sync", "toggle")]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                plan(dict(action=action, value=value))

    def test_permission_boundaries(self):
        host = SimpleNamespace(devices={"p"}, agents={"p"}, sharing=set(), apps=set())
        tasks = SimpleNamespace(host=host)
        for action in [*desktop.INPUTS, "private_window", "clipboard_sync"]:
            with self.subTest(action=action), self.assertRaises(ValueError):
                Tasks.check(tasks, "p", action, True)
        host.apps.add("p")
        for action in [*desktop.INPUTS, "private_window"]:
            Tasks.check(tasks, "p", action, True)
        with self.assertRaises(ValueError):
            Tasks.check(tasks, "p", "clipboard_sync", True)

    async def test_close_verifies_exact_target(self):
        with patch("desktop_actions.windows", side_effect=[[self.window], []]), \
                patch("desktop_actions.active_window", return_value=("Editor", "id")):
            result = await self.run_action("close_window", "Editor")
        self.assertEqual(result, "Window closed")
        self.host.keyboard.press.assert_called_once_with("F4", 2, self.allowed)

    async def test_ambiguous_or_changed_window_never_closed(self):
        with patch("desktop_actions.windows", return_value=[self.window, self.window]), self.assertRaises(ValueError):
            await self.run_action("close_window", "Editor")
        with patch("desktop_actions.windows", return_value=[self.window]), patch("asyncio.sleep"), \
                patch("desktop_actions.active_window", return_value=("Editor", "other")), self.assertRaises(ValueError):
            await self.run_action("hotkey", "ALT+F4")
        self.host.keyboard.press.assert_not_called()

    async def test_close_pending_no_second_attempt(self):
        with patch("desktop_actions.windows", return_value=[self.window]), patch("asyncio.sleep"), \
                patch("desktop_actions.active_window", return_value=("Editor", "id")), self.assertRaises(ValueError):
            await self.run_action("close_window", "active")
        self.host.keyboard.press.assert_called_once()

    async def test_chord_and_pointer(self):
        with patch("desktop_actions.active_window", return_value=("Editor", "id")):
            await self.run_action("hotkey", "Ctrl+Shift+S")
            await self.run_action("move_pointer", "64,-32")
            await self.run_action("click", "left")
            await self.run_action("scroll", "-3")
        self.host.keyboard.press.assert_called_once_with("S", 5, self.allowed)
        self.assertEqual([c.args[0] for c in self.host.controls.apply.call_args_list],
                         [dict(type="move", x=64, y=-32), dict(type="left"), dict(type="scroll", y=-3)])

    async def test_cancel_click_on_focus_change(self):
        with patch("desktop_actions.active_window", side_effect=[("A", "1"), ("B", "2")]), self.assertRaises(ValueError):
            await self.run_action("click", "left")
        self.host.controls.apply.assert_not_called()

    async def test_private_session_close_is_scoped(self):
        sessions = Sessions()
        target = SimpleNamespace(lock=asyncio.Lock(), target="one", call=AsyncMock(),
                                 process=SimpleNamespace(returncode=None, wait=AsyncMock()))
        sessions.tabs["owner", "one"] = target
        for owner, thread in [("other", "one"), ("owner", "other")]:
            with self.assertRaises(ValueError):
                await sessions.control(owner, thread, "close", self.allowed)
        with self.assertRaises(ValueError):
            await sessions.control("owner", "one", "close", Mock(side_effect=ValueError("Revoked")))
        target.call.assert_not_called()
        await sessions.control("owner", "one", "close", self.allowed)
        target.call.assert_awaited_once_with("Browser.close")
        target.process.wait.assert_awaited_once()
        self.assertFalse(sessions.available("owner", "one"))

    async def test_private_history_bounds(self):
        sessions = Sessions()
        target = SimpleNamespace(lock=asyncio.Lock(), target="one", verify=AsyncMock(),
                                 call=AsyncMock(side_effect=[{}, {"sessionId": "s"},
                                                            {"currentIndex": 0, "entries": [{"id": 22}]}, {}]),
                                 process=SimpleNamespace(returncode=None))
        sessions.tabs["owner", "one"] = target
        with self.assertRaisesRegex(ValueError, "No page"):
            await sessions.control("owner", "one", "back", self.allowed)
        self.assertEqual(target.call.await_args.args, ("Target.detachFromTarget",))
