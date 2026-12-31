"""One local browser track for the current paired viewer."""
import asyncio
from pathlib import Path
import secrets
import webbrowser

from aiohttp import web, WSMsgType
import window_video


class BrowserSurface:
    control = False
    size = (0, 0)
    window_quality = "smooth"

    def __init__(self, kind):
        if kind not in ("browser", "window"):
            raise ValueError("Unknown surface")
        self.kind = kind
        self.key = secrets.token_urlsafe(32)
        self.ready = asyncio.Event()
        self.want_video = False
        self.video = None
        self.window_log = []
        self.latest = self.socket = self.runner = None
        self.closed = False

    async def page(self, request):
        if request.host != self.host or self.socket is not None:
            raise web.HTTPForbidden()
        html = Path(__file__).with_name("window_surface.html").read_text()
        html = html.replace("@video@", "true" if self.want_video else "false")
        return web.Response(text=html.replace("@kind@", self.kind), content_type="text/html", headers={
            "Referrer-Policy": "no-referrer", "Cache-Control": "no-store",
            "Content-Security-Policy": f"default-src 'none'; connect-src ws://{self.host}; "
                                       "script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'"})

    async def receive(self, request):
        if (request.host != self.host or request.headers.get("Origin") != "http://" + self.host
                or self.socket is not None or self.closed
                or not secrets.compare_digest(request.match_info["key"].encode(), self.key.encode())):
            raise web.HTTPForbidden()
        ws = web.WebSocketResponse(max_msg_size=2**21, compress=False, heartbeat=10)
        if not ws.can_prepare(request).ok:
            raise web.HTTPBadRequest()
        self.socket = ws
        try:
            await ws.prepare(request)
            first = True
            async for message in ws:
                if first and self.want_video and message.type == WSMsgType.TEXT and message.data == "vp8":
                    self.video = window_video.VideoSlot()
                    self.want_video = False
                    continue
                frame = message.data
                if self.video:
                    if message.type != WSMsgType.BINARY or self.closed:
                        break
                    try:
                        window_video.validate(frame, 1280, first)
                    except ValueError:
                        break
                    first = False
                    await self.video.offer(self, frame)
                    if self.closed:
                        break
                    await ws.send_str("ok")
                    continue
                first = False
                if (message.type != WSMsgType.BINARY or not frame.startswith(b"\xff\xd8")
                        or not frame.endswith(b"\xff\xd9") or self.closed):
                    break
                self.latest = frame
                self.ready.set()
                await ws.send_str("ok")
        except ConnectionError:
            pass
        finally:
            self.closed = True
            self.ready.set()
        return ws

    async def start(self):
        app = web.Application()
        app.router.add_get("/", self.page)
        app.router.add_get("/frame/{key}", self.receive)
        self.runner = web.AppRunner(app, access_log=None, shutdown_timeout=1)
        await self.runner.setup()
        await web.TCPSite(self.runner, "127.0.0.1", 0).start()
        self.host = "127.0.0.1:" + str(self.runner.addresses[0][1])
        if not await asyncio.to_thread(webbrowser.open_new_tab, f"http://{self.host}/#{self.key}"):
            raise RuntimeError("Cannot open the laptop browser")
        try:
            await asyncio.wait_for(self.ready.wait(), 60)
        except TimeoutError:
            raise RuntimeError("Browser picker timed out. Start again and choose the requested source.") from None
        self.check()

    def check(self):
        if self.closed:
            raise RuntimeError("Browser sharing ended. Check the picker on Linux.")

    async def next_frame(self):
        if self.video:
            return await self.video.take(self)
        try:
            await asyncio.wait_for(self.ready.wait(), 1.5)
        except TimeoutError:
            pass
        self.ready.clear()
        self.check()
        return self.latest

    async def close(self):
        self.closed = True
        if self.video:
            self.video.free.set()
        self.ready.set()
        if self.socket is not None and self.socket.prepared:
            await self.socket.close(drain=False)
        if self.runner:
            await self.runner.cleanup()
        self.latest = None
