import asyncio
import unittest
from unittest.mock import AsyncMock, Mock, patch

from private_tab import PrivateTab, Sessions


class PrivateTabs(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.sessions = Sessions()
        self.allowed = Mock(return_value=True)

    async def test_exact_tab(self):
        tab = PrivateTab("brave")
        tab.target, tab.context = "tab", "context"
        tab.call = AsyncMock(side_effect=[
            {"targetInfo": dict(targetId="tab", browserContextId="context", type="page")},
            {"sessionId": "session"}, {"frameId": "frame"}, {}, {},
        ])
        self.sessions.tabs["phone", "chat"] = tab
        await self.sessions.visit("phone", "chat", "brave|private|youtube|tmkoc", True, self.allowed)
        calls = tab.call.await_args_list
        self.assertEqual(calls[1].kwargs, dict(targetId="tab", flatten=True))
        self.assertEqual(calls[2].args, ("Page.navigate", "session"))
        self.assertEqual(calls[2].kwargs["url"], "https://www.youtube.com/results?search_query=tmkoc")
        self.assertEqual(calls[3].kwargs, dict(targetId="tab"))

    async def test_owner_chat_mode_and_browser(self):
        self.sessions.tabs["a", "one"] = PrivateTab("brave")
        with patch("browse.command") as command, patch("browse.start") as launch:
            for owner, thread, browser in [("b", "one", "brave"), ("a", "two", "brave"),
                                           ("a", "one", "edge"), ("a", "one", "brave")]:
                with self.assertRaises(ValueError):
                    await self.sessions.visit(owner, thread, browser + "|private|youtube|abc", True, self.allowed)
            with self.assertRaises(ValueError):
                await self.sessions.visit("a", "one", "brave|normal|youtube|abc", True, self.allowed)
            command.assert_not_called()
            launch.assert_not_called()

    async def test_mismatch_or_permission_loss_aborts_before_navigation(self):
        for context in ("expected", "wrong"):
            tab = PrivateTab("brave")
            tab.target, tab.context = "id", "expected"
            tab.call = AsyncMock(side_effect=[
                {"targetInfo": dict(targetId="id", browserContextId=context, type="page")},
                {"sessionId": "session"},
            ])
            self.sessions.tabs["p", "c"] = tab
            allowed = Mock(side_effect=[True, ValueError("Revoked")])
            with self.assertRaises(ValueError):
                await self.sessions.visit("p", "c", "brave|private|youtube|abc", True, allowed)
            self.assertFalse(self.sessions.tabs)
            self.assertNotIn("Page.navigate", [c.args[0] for c in tab.call.await_args_list])

    async def test_launch_then_resume(self):
        async def start(tab, executable, allowed):
            tab.target = "first"
            tab.cleanup = asyncio.get_running_loop().create_future()

        with patch("browse.command", return_value=["brave", "--incognito", "url"]), \
                patch.object(PrivateTab, "start", autospec=True, side_effect=start) as opened, \
                patch.object(PrivateTab, "navigate", autospec=True) as visit:
            await self.sessions.visit("a", "1", "brave|private|site|youtube", False, self.allowed)
            await self.sessions.visit("a", "1", "brave|private|youtube|a & b", True, self.allowed)
            opened.assert_awaited_once()
            self.assertIs(visit.await_args_list[0].args[0], visit.await_args_list[1].args[0])
            self.assertTrue(visit.await_args.args[1].endswith("search_query=a+%26+b"))
            self.sessions.clear("b")
            self.assertTrue(self.sessions.tabs)
            self.sessions.clear("a", "1")
            self.assertFalse(self.sessions.tabs)

    async def test_unsupported_browser_never_resumes_as_regular(self):
        with patch("browse.command", return_value=["firefox", "--private-window", "url"]), \
                patch("browse.start") as launch:
            await self.sessions.visit("a", "1", "firefox|private|site|youtube", False, self.allowed)
            with self.assertRaises(ValueError):
                await self.sessions.visit("a", "1", "firefox|private|youtube|xyz", True, self.allowed)
            launch.assert_called_once()
