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
from panel_eis import Desktop
from portal import Portal
from server import Host


async def test(folder):
    token = secrets.token_urlsafe(32)
    host = Host(folder, None, None)
    host.save({hashlib.sha256(token.encode()).hexdigest(): "Panel"})
    host.mirror.approve = AsyncMock(return_value=True)
    desktop = Desktop([(b"eDP-1", (0, 0, 1920, 1080)), (b"Virtual-1", (1920, 60, 960, 540))])
    completed = []
    points = []

    async def start(source):
        assert source.control and source.independent and source.profile == "light"
        source.node, source.size = 47, (960, 540)
        source.bus = SimpleNamespace(connected=True, disconnect=lambda: None)
        source.mapping = "Virtual-1"
        source.call = desktop.connect
        source.session = "/session"
        source.next_frame = feedback

    async def feedback():
        i = len(completed)
        x, y = 1920 + i * 53 % 800, 60 + i * 13 % 450
        while True:
            event = await desktop.received.get()
            if event == (801,):
                assert points[-1] == i % 17 + 1
                break
            kind, hits, px, py = event
            assert hits == [b"Virtual-1"]
            if not points:
                assert kind == 800 and (px, py) == (x, y)
            else:
                assert kind == 802 and px - x == py - y > points[-1]
            points.append(px - x)
        completed.append(len(points))
        points.clear()
        data = BytesIO()
        Image.new("L", (32, 18), i % 251).save(data, "JPEG", quality=100)
        return data.getvalue()

    server = await asyncio.start_server(host.handle, "127.0.0.1", 0, ssl=host.context)
    try:
        async with server, asyncio.timeout(100):
            address = f"deskpilot1|127.0.0.1|{server.sockets[0].getsockname()[1]}|{host.pin}|{token}"
            with patch.dict(os.environ, XDG_SESSION_TYPE="wayland"), patch("display_audio.outputs", return_value=[]), \
                    patch.object(Portal, "start", start):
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
        desktop.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        asyncio.run(test(Path(root)))
