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

    async def test_blank_request_recovers_after_browser_exit(self):
        with patch("browse.command", return_value=["brave", "--incognito", "about:blank"]), \
                patch.object(PrivateTab, "start", side_effect=ValueError("started")) as start:
            with self.assertRaisesRegex(ValueError, "unavailable"):
                await self.sessions.visit("p", "c", "brave|private|youtube|abc", True, self.allowed)
            start.assert_not_called()
            with self.assertRaisesRegex(ValueError, "started"):
                await self.sessions.visit("p", "c", "brave|private|home|-", True, self.allowed)
            start.assert_awaited_once()
            self.assertFalse(self.sessions.tabs)

    async def test_reopen_replaces_only_a_missing_target(self):
        for missing_context in (False, True):
            tab = PrivateTab("brave")
            tab.target, tab.context = "gone", "old"
            context = "new" if missing_context else "old"
            self.sessions.tabs["p", "c"] = tab
            replies = [ValueError("gone"), {"targetInfos": [{"targetId": "another"}]},
                       {"browserContextIds": [] if missing_context else ["old"]}]
            if missing_context:
                replies.append({"browserContextId": "new"})
            replies.extend([{"targetId": "fresh"},
                            {"targetInfo": dict(targetId="fresh", type="page", browserContextId=context)}, {}])
            tab.call = AsyncMock(side_effect=replies)
            await self.sessions.visit("p", "c", "brave|private|home|-", True, self.allowed)
            self.assertEqual(tab.call.await_args.kwargs, dict(targetId="fresh"))
            self.assertEqual(tab.context, context)
            self.assertNotIn("Page.navigate", [c.args[0] for c in tab.call.await_args_list])

    async def test_blank_request_never_navigates_an_existing_tab(self):
        tab = PrivateTab("brave")
        tab.target, tab.context = "id", "expected"
        self.sessions.tabs["p", "c"] = tab
        for context in ("wrong", "expected"):
            tab.call = AsyncMock(side_effect=[
                {"targetInfo": dict(targetId="id", type="page", browserContextId=context)},
                {"targetInfos": [{"targetId": "id"}]}])
            run = self.sessions.visit("p", "c", "brave|private|home|-", True, self.allowed)
            if context == "wrong":
                with self.assertRaises(ValueError):
                    await run
                self.assertEqual(tab.call.await_args.args, ("Target.getTargets",))
            else:
                await run
                self.assertEqual(tab.call.await_args.args, ("Target.activateTarget",))
            self.assertEqual(tab.call.await_count, 2)

    async def test_startup_failure_is_not_a_missing_tab(self):
        from private_tab import LOST, START_FAILED
        from tasks import Tasks

        with patch("browse.command", return_value=["brave", "--incognito", "about:blank"]), \
                patch.object(PrivateTab, "start", side_effect=EOFError):
            with self.assertRaisesRegex(ValueError, "Could not start"):
                await self.sessions.visit("p", "c", "brave|private|home|-", False, self.allowed)
        self.assertFalse(self.sessions.tabs)
        job = dict(private=True, state="failed", text="hidden", thread="hidden")
        for message in (LOST, START_FAILED):
            record = Tasks.record(dict(job, reason=message))
            self.assertEqual(record["reason"], message)
            self.assertEqual(record.get("missing"), "private" if message == LOST else None)
            self.assertNotIn("hidden", str(record))

    async def test_window_transition_waits_for_normal_and_verifies(self):
        tab = PrivateTab("brave")
        tab.verify = AsyncMock()

        def bounds(state):
            return {"windowId": 7, "bounds": {"windowState": state}}

        tab.call = AsyncMock(side_effect=[bounds("fullscreen"), {}, bounds("fullscreen"),
                                          bounds("normal"), {}, bounds("maximized")])
        self.assertEqual(await tab.window_state("maximize", self.allowed), "maximized")
        changes = [c.kwargs for c in tab.call.await_args_list if c.args[0] == "Browser.setWindowBounds"]
        self.assertEqual(changes, [dict(windowId=7, bounds=dict(windowState=state))
                                   for state in ("normal", "maximized")])

    async def test_no_false_success_on_ignored_resize_or_moved_tab(self):
        tab = PrivateTab("brave")
        tab.verify = AsyncMock()
        normal = dict(windowId=1, bounds=dict(windowState="normal"))
        for reply in [normal, dict(windowId=2, bounds=dict(windowState="fullscreen"))]:
            tab.call = AsyncMock(side_effect=[normal, {}, *([reply] * 8)])
            with patch("asyncio.sleep"), self.assertRaisesRegex(ValueError, "Could not verify"):
                await tab.window_state("fullscreen", self.allowed)
            writes = [c for c in tab.call.await_args_list if c.args[0] == "Browser.setWindowBounds"]
            self.assertEqual(len(writes), 1)

    async def test_revocation_before_resize(self):
        tab = PrivateTab("brave")
        tab.verify = AsyncMock()
        tab.call = AsyncMock(return_value=dict(windowId=1, bounds=dict(windowState="normal")))
        with self.assertRaisesRegex(ValueError, "Revoked"):
            await tab.window_state("fullscreen", Mock(side_effect=[True, ValueError("Revoked")]))
        tab.call.assert_awaited_once_with("Browser.getWindowForTarget", targetId=tab.target)
