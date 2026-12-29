"""Stream a moving GStreamer test pattern through the Linux server to the Java client."""
import asyncio
import hashlib
import os
from pathlib import Path
import secrets
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

from portal import Portal, encoding, video_filters
from server import Host


async def start(source):
    source.bus = SimpleNamespace(connected=True, disconnect=lambda: None)
    source.node = 17
    source.size = (900, 1600) if source.profile == "sharp" else (1600, 900)
    w, h, source.rate, quality = encoding(source.size, source.profile)
    source.process = await asyncio.create_subprocess_exec(
        "gst-launch-1.0", "-q", "videotestsrc", "is-live=true", "pattern=ball", "!",
        f"video/x-raw,width={source.size[0]},height={source.size[1]},framerate={source.rate}/1",
        *video_filters(w, h, quality), stdout=asyncio.subprocess.PIPE, limit=2**21)
    source.pump = asyncio.create_task(source.frames())
    await source.frame_ready.wait()
    source.check()


async def test(folder):
    host = Host(folder, None, None)
    token = secrets.token_urlsafe(32)
    host.save({hashlib.sha256(token.encode()).hexdigest(): "Test"})
    scopes, events = [], []

    async def approve(name, address, scope):
        scopes.append(scope)
        return True

    async def notify(source, kind, signature, *args):
        assert source.control and source.profile != "sharp"
        events.append((kind, args))

    host.mirror.approve = approve
    server = await asyncio.start_server(host.handle, "127.0.0.1", 0, ssl=host.context)
    count = 2052 if os.getenv("ORBIX_DISPLAY_SOAK") == "1" else 684
    async with server, asyncio.timeout(160 * (count // 684)):
        address = f"deskpilot1|127.0.0.1|{server.sockets[0].getsockname()[1]}|{host.pin}|{token}"
        with patch.object(Portal, "start", start), patch.object(Portal, "notify", notify), \
                patch.dict(os.environ, XDG_SESSION_TYPE="wayland"):
            client = await asyncio.create_subprocess_exec(
                "java", "-ea", f"-Dorbix.frames={count}", "-cp", os.environ["PROBE_CP"], "dev.deskpilot.remote.DisplayProbe",
                stdin=asyncio.subprocess.PIPE)
            try:
                await client.communicate((address + "\n").encode())
                assert client.returncode == 0
                assert scopes == ["extend_touch", "extend", "extend_touch"]
                group = 5 + 2 * ((count + 29) // 30)
                assert len(events) == 2 * group
                scrolls = []
                for start_at in (0, group):
                    first, pressed, down, moved, up = events[start_at:start_at + 5]
                    assert first == pressed and first[0] == moved[0] == "PointerMotionAbsolute"
                    assert first[1][0] == moved[1][0] == 17 and first != moved
                    assert down == ("PointerButton", (272, 1)) and up == ("PointerButton", (272, 0))
                    scrolls.extend(events[start_at + 5:start_at + group])
                for motion, scroll in zip(scrolls[::2], scrolls[1::2]):
                    assert motion[0] == "PointerMotionAbsolute" and motion[1][0] == 17
                    assert scroll == ("PointerAxisDiscrete", (0, 1))
                if host.mirror.task:
                    await asyncio.gather(host.mirror.task, return_exceptions=True)
                assert not host.mirror.extended and host.mirror.task is None
            finally:
                if client.returncode is None:
                    client.kill()
                    await client.wait()
                host.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        asyncio.run(test(Path(root)))
