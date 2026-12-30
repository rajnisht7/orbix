"""Java display client and Linux host over TLS with simulated focus and keys."""
import asyncio
import hashlib
import os
from pathlib import Path
import secrets
import tempfile
from unittest.mock import AsyncMock, Mock, patch

from display_editor import Editor
from portal import Portal
from server import Host


async def test(folder):
    host = Host(folder, None, None)
    token = secrets.token_urlsafe(32)
    owner = hashlib.sha256(token.encode()).hexdigest()
    host.save({owner: "Phone"})
    host.set_apps(owner, True)
    host.mirror.approve = AsyncMock(return_value=True)
    host.keyboard = Mock()
    keys = []
    done = asyncio.Event()
    loop = asyncio.get_running_loop()

    def press(key, mods, allowed):
        assert allowed()
        keys.append((key, mods))
        if len(keys) == 3:
            loop.call_soon_threadsafe(done.set)

    host.keyboard.press.side_effect = press

    async def start(source):
        source.size = (800, 600)
        source.mapping = "Virtual-1"

    async def frame(source):
        await asyncio.sleep(.015)
        return b"frame"

    async def watch(editor):
        editor.row = ["editor"]
        editor.tree = Mock()
        task = asyncio.create_task(editor.type_keys())
        try:
            await done.wait()
            editor.update("[]")
            await asyncio.Future()
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    locate = AsyncMock(return_value=["bus", "/field"])
    server = await asyncio.start_server(host.handle, "127.0.0.1", 0, ssl=host.context)
    try:
        async with server, asyncio.timeout(15):
            address = f"deskpilot1|127.0.0.1|{server.sockets[0].getsockname()[1]}|{host.pin}|{token}"
            with patch.dict(os.environ, XDG_SESSION_TYPE="wayland"), patch("display_audio.outputs", AsyncMock(return_value=set())), \
                    patch.object(Portal, "start", start), patch.object(Portal, "connect_panel", AsyncMock()), \
                    patch.object(Portal, "input", AsyncMock()), patch.object(Portal, "next_frame", frame), \
                    patch.object(Editor, "run", watch), patch("display_editor.locate", locate), \
                    patch("display_editor.focused", AsyncMock(return_value=True)):
                client = await asyncio.create_subprocess_exec(
                    "java", "-ea", "-cp", os.environ["PROBE_CP"], "dev.deskpilot.remote.EditorProbe",
                    stdin=asyncio.subprocess.PIPE)
                try:
                    await client.communicate((address + "\n").encode())
                    assert client.returncode == 0
                    assert locate.await_args.args[2] == [200, 300]
                    assert keys == [("H", 4), ("I", 0), ("1", 4), ("T", 4), ("E", 0), ("S", 0), ("T", 0)], keys
                finally:
                    if client.returncode is None:
                        client.kill()
                        await client.wait()
    finally:
        host.close()


with tempfile.TemporaryDirectory() as folder:
    asyncio.run(test(Path(folder)))
print("Display keyboard negotiation, typing, focus loss and stale input passed over TLS")
