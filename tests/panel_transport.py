"""Real Orbix TLS with a virtual touchscreen and synthetic JPEG feedback."""
import asyncio
import hashlib
from io import BytesIO
import os
from pathlib import Path
import secrets
import tempfile
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from PIL import Image
from portal import Portal
from server import Host


async def test(folder):
    token = secrets.token_urlsafe(32)
    host = Host(folder, None, None)
    host.save({hashlib.sha256(token.encode()).hexdigest(): "Panel"})
    host.mirror.approve = AsyncMock(return_value=True)
    queue = asyncio.Queue()
    completed = []
    points = []

    async def start(source):
        assert source.control and source.independent and source.profile == "light"
        source.node, source.size = 47, (960, 540)
        source.bus = SimpleNamespace(connected=True, disconnect=lambda: None)
        source.next_frame = queue.get

    async def notify(source, kind, signature, *args):
        i = len(completed)
        x, y = i * 53 % 800, i * 13 % 450
        if kind == "TouchDown":
            assert not points and args == (47, 0, x, y)
            points.append(0)
        elif kind == "TouchMotion":
            assert args[:2] == (47, 0) and args[2] - x == args[3] - y > points[-1]
            points.append(args[2] - x)
        else:
            assert kind == "TouchUp" and args == (0,) and points[-1] == i % 17 + 1
            completed.append(len(points))
            points.clear()
            data = BytesIO()
            Image.new("L", (32, 18), i % 251).save(data, "JPEG", quality=100)
            queue.put_nowait(data.getvalue())

    server = await asyncio.start_server(host.handle, "127.0.0.1", 0, ssl=host.context)
    try:
        async with server, asyncio.timeout(100):
            address = f"deskpilot1|127.0.0.1|{server.sockets[0].getsockname()[1]}|{host.pin}|{token}"
            with patch.dict(os.environ, XDG_SESSION_TYPE="wayland"), patch("display_audio.outputs", return_value=[]), \
                    patch.object(Portal, "start", start), patch.object(Portal, "notify", notify):
                client = await asyncio.create_subprocess_exec(
                    "java", "-ea", "-cp", os.environ["PROBE_CP"], "dev.deskpilot.remote.PanelProbe",
                    stdin=asyncio.subprocess.PIPE)
                try:
                    await client.communicate((address + "\n").encode())
                    assert client.returncode == 0 and len(completed) == 2052 and not points
                    host.mirror.approve.assert_awaited_once()
                finally:
                    if client.returncode is None:
                        client.kill()
                        await client.wait()
    finally:
        host.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        asyncio.run(test(Path(root)))
