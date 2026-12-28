"""Navigate only the private tab opened for this conversation."""
import asyncio
import json
import os
import sys
import tempfile

import browse


# Chromium expects its control pipes on descriptors 3 and 4.
LAUNCH = """
import os, sys
os.dup2(0, 3)
os.dup2(1, 4)
os.dup2(2, 0)
os.dup2(2, 1)
os.execv(sys.argv[1], sys.argv[1:])
"""
LOST = "Private tab unavailable. Open a new private window to continue."
START_FAILED = "Could not start a managed private browser. Check the Linux browser installation and desktop session."


WINDOW_STATES = {"fullscreen": "fullscreen", "maximize": "maximized",
                 "minimize": "minimized", "restore": "normal"}
CONTROLS = ("close", "focus", "reload", "back", "forward", *WINDOW_STATES, "toggle_fullscreen")
UNCONFIRMED = "Could not verify the private window state. Check the browser and window manager."


class PrivateTab:
    def __init__(self, browser):
        self.browser = browser
        self.process = None
        self.cleanup = None
        self.target = None
        self.context = None
        self.serial = 0
        self.lock = asyncio.Lock()

    async def start(self, executable, allowed):
        profile = tempfile.TemporaryDirectory(prefix="orbix-private-", ignore_cleanup_errors=True)
        try:
            allowed()
            self.process = await asyncio.create_subprocess_exec(
                sys.executable, "-c", LAUNCH, os.path.abspath(executable),
                "--user-data-dir=" + profile.name, "--remote-debugging-pipe",
                "--no-first-run", "--no-default-browser-check", "--no-startup-window",
                browse.BROWSERS[self.browser][2], stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
                limit=1024 * 1024, start_new_session=True)
        except BaseException:
            profile.cleanup()
            raise
        self.cleanup = asyncio.create_task(self.reap(profile))
        await self.new_window(allowed)

    async def new_window(self, allowed):
        allowed()
        if self.context is None:
            context = await self.call("Target.createBrowserContext", disposeOnDetach=True)
            self.context = context["browserContextId"]
        allowed()
        tab = await self.call("Target.createTarget", url="about:blank", browserContextId=self.context,
                              newWindow=True)
        self.target = tab["targetId"]

    async def reap(self, profile):
        try:
            await self.process.wait()
        finally:
            await asyncio.to_thread(profile.cleanup)

    def close(self):
        if self.process and self.process.returncode is None:
            self.process.stdin.close()
            try:
                self.process.terminate()
            except ProcessLookupError:
                pass

    async def call(self, method, session=None, **params):
        self.serial += 1
        packet = dict(id=self.serial, method=method, params=params)
        if session:
            packet["sessionId"] = session
        self.process.stdin.write(json.dumps(packet).encode() + b"\0")
        await self.process.stdin.drain()
        while True:
            data = await self.process.stdout.readuntil(b"\0")
            reply = json.loads(data[:-1])
            if reply.get("id") == self.serial:
                if "error" in reply:
                    if method in ("Browser.getWindowForTarget", "Browser.setWindowBounds"):
                        raise ValueError(UNCONFIRMED)
                    raise ValueError(LOST)
                return reply["result"]

    async def verify(self):
        current = (await self.call("Target.getTargetInfo", targetId=self.target))["targetInfo"]
        if (current.get("type") != "page" or current.get("targetId") != self.target
                or current.get("browserContextId") != self.context):
            raise ValueError(LOST)

    async def window_state(self, operation, allowed):
        async def read():
            allowed()
            await self.verify()
            info = await self.call("Browser.getWindowForTarget", targetId=self.target)
            return info["windowId"], info["bounds"]["windowState"]

        window, current = await read()
        if operation == "toggle_fullscreen":
            desired = "normal" if current == "fullscreen" else "fullscreen"
        else:
            desired = WINDOW_STATES[operation]
        if current == desired:
            return current

        # Chromium may ignore transitions between two non-normal states.
        states = [desired] if "normal" in (current, desired) else ["normal", desired]
        for state in states:
            allowed()
            await self.call("Browser.setWindowBounds", windowId=window, bounds={"windowState": state})
            for delay in (0, .025, .05, .1, .2, .3, .4, .5):
                if delay:
                    await asyncio.sleep(delay)
                actual, current = await read()
                if actual != window:
                    raise ValueError(UNCONFIRMED)
                if current == state:
                    break
            else:
                raise ValueError(UNCONFIRMED)
        return current

    async def reopen(self, allowed):
        allowed()
        try:
            await self.verify()
        except ValueError:
            # A closed tab can leave the process and sibling tabs running.
            targets = (await self.call("Target.getTargets"))["targetInfos"]
            if any(item["targetId"] == self.target for item in targets):
                raise ValueError(LOST)
            contexts = (await self.call("Target.getBrowserContexts"))["browserContextIds"]
            if self.context not in contexts:
                self.context = None
            await self.new_window(allowed)
            await self.verify()
        allowed()
        await self.call("Target.activateTarget", targetId=self.target)

    async def navigate(self, url, allowed):
        allowed()
        await self.verify()
        session = (await self.call("Target.attachToTarget", targetId=self.target, flatten=True))["sessionId"]
        allowed()
        result = await self.call("Page.navigate", session, url=url)
        if result.get("errorText") or not result.get("frameId"):
            raise ValueError("Private navigation failed")
        allowed()
        await self.call("Target.activateTarget", targetId=self.target)
        await self.call("Target.detachFromTarget", sessionId=session)


class Sessions:
    def __init__(self):
        self.tabs = {}

    def available(self, owner, thread):
        tab = self.tabs.get((owner, thread))
        return bool(tab and tab.target and tab.process and tab.process.returncode is None)

    async def control(self, owner, thread, operation, allowed):
        key = owner, thread
        tab = self.tabs.get(key)
        if not self.available(owner, thread):
            raise ValueError(LOST)
        try:
            async with tab.lock, asyncio.timeout(8):
                allowed()
                if self.tabs.get(key) is not tab:
                    raise ValueError(LOST)
                if operation == "close":
                    # This process belongs exclusively to this phone and chat.
                    try:
                        await tab.call("Browser.close")
                    except (EOFError, BrokenPipeError):
                        pass
                    await tab.process.wait()
                    if self.tabs.get(key) is tab:
                        self.tabs.pop(key)
                    return "Private window closed"
                if operation in WINDOW_STATES or operation == "toggle_fullscreen":
                    state = await tab.window_state(operation, allowed)
                    return "Verified window state: " + state
                await tab.verify()
                allowed()
                await tab.call("Target.activateTarget", targetId=tab.target)
                if operation == "focus":
                    return "Private tab activated"
                session = (await tab.call("Target.attachToTarget", targetId=tab.target, flatten=True))["sessionId"]
                try:
                    allowed()
                    if operation == "reload":
                        await tab.call("Page.reload", session)
                    elif operation in ("back", "forward"):
                        history = await tab.call("Page.getNavigationHistory", session)
                        index = history["currentIndex"] + (-1 if operation == "back" else 1)
                        if not 0 <= index < len(history["entries"]):
                            raise ValueError("No page in that direction")
                        allowed()
                        await tab.call("Page.navigateToHistoryEntry", session, entryId=history["entries"][index]["id"])
                    else:
                        raise ValueError("Unknown private operation")
                finally:
                    await tab.call("Target.detachFromTarget", sessionId=session)
                return "Private navigation requested"
        except (OSError, EOFError, KeyError, asyncio.LimitOverrunError) as error:
            raise ValueError(LOST) from error

    def clear(self, owner=None, thread=None):
        for key in list(self.tabs):
            if (owner is None or key[0] == owner) and (thread is None or key[1] == thread):
                self.tabs.pop(key).close()

    async def visit(self, owner, thread, value, resume, allowed):
        browser, mode, url = browse.parse(value)
        if mode != "private":
            raise ValueError(LOST)
        key = (owner, thread)
        blank = url == "about:blank"
        tab = self.tabs.get(key)
        if resume and blank and browser != "firefox" and (not tab or (
                tab.browser == browser and tab.process and tab.process.returncode is not None)):
            # Only an explicit blank window can start a replacement session.
            self.tabs.pop(key, None)
            resume = False
        if resume:
            if not tab or tab.browser != browser or not tab.target:
                raise ValueError(LOST)
        else:
            allowed()
            args = await asyncio.to_thread(browse.command, value)
            allowed()
            if key in self.tabs:
                raise ValueError("This chat already has a private tab")
            if browser == "firefox" or len(args) != 3:
                return await asyncio.to_thread(browse.start, args, allowed)
            if sum(k[0] == owner for k in self.tabs) >= 4:
                raise ValueError("Close an existing private session first")
            tab = self.tabs[key] = PrivateTab(browser)
        try:
            async with tab.lock, asyncio.timeout(20):
                if not resume:
                    await tab.start(args[0], allowed)

                    def remove(_):
                        if self.tabs.get(key) is tab:
                            self.tabs.pop(key)

                    tab.cleanup.add_done_callback(remove)
                if self.tabs.get(key) is not tab:
                    raise ValueError(LOST)
                if blank:
                    await tab.reopen(allowed)
                    return "Private tab activated"
                await tab.navigate(url, allowed)
                return "Private tab navigation accepted"
        except BaseException as error:
            if self.tabs.get(key) is tab and not (resume and blank):
                self.clear(owner, thread)
            transport = isinstance(error, (OSError, EOFError, KeyError, asyncio.LimitOverrunError))
            if not resume and not tab.target and (transport or isinstance(error, TimeoutError) or str(error) == LOST):
                raise ValueError(START_FAILED) from error
            if transport:
                raise ValueError(LOST) from error
            raise
