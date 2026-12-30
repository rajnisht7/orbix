"""Run DisplayEditorTest against a temporary host with a blinking text cursor."""
import asyncio
import hashlib
from io import BytesIO
import os
from pathlib import Path
import secrets
import sys
import tempfile
from unittest.mock import AsyncMock, Mock, patch

from PIL import Image, ImageDraw
from display_editor import Editor
from portal import Portal
from server import Host


def frame(cursor):
    image = Image.new("RGB", (500, 300), "white")
    if cursor:
        ImageDraw.Draw(image).line((5, 12, 5, 27), fill="black")
    out = BytesIO()
    image.save(out, "JPEG", quality=72)
    return out.getvalue()


async def run(folder, command):
    host = Host(folder, None, None)
    token = secrets.token_urlsafe(32)
    key = hashlib.sha256(token.encode()).hexdigest()
    host.save({key: "Test"})
    host.set_apps(key, True)
    host.mirror.approve = AsyncMock(return_value=True)
    host.keyboard = Mock()
    frames = [frame(False), frame(True)]

    async def start(source):
        source.size = (500, 300)
        source.mapping = "Virtual-1"

    async def capture(source):
        await asyncio.sleep(.04)
        return frames[int(asyncio.get_running_loop().time() * 2) % 2]

    async def window(changed, editor):
        assert editor == "Virtual-1"
        changed('["test",12,0,0,500,300,0,0,500,300]')
        await asyncio.Future()

    server = await asyncio.start_server(host.handle, "127.0.0.1", 0, ssl=host.context)
    try:
        async with server, asyncio.timeout(100):
            address = f"deskpilot1|127.0.0.1|{server.sockets[0].getsockname()[1]}|{host.pin}|{token}"
            with patch.dict(os.environ, XDG_SESSION_TYPE="wayland"), \
                    patch("display_audio.outputs", AsyncMock(return_value=set())), \
                    patch.object(Portal, "start", start), patch.object(Portal, "connect_panel", AsyncMock()), \
                    patch.object(Portal, "input", AsyncMock()), patch.object(Portal, "next_frame", capture), \
                    patch("display_editor.kwin", window), patch.object(Editor, "accessibility", AsyncMock()):
                client = await asyncio.create_subprocess_exec(*command, env=dict(os.environ, ORBIX_EDITOR_TEST=address))
                try:
                    assert await client.wait() == 0
                    host.keyboard.press.assert_called_once()
                    assert host.keyboard.press.call_args.args[:2] == ("G", 4)
                finally:
                    if client.returncode is None:
                        client.kill()
                        await client.wait()
    finally:
        host.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(run(Path(folder), sys.argv[1:]))
