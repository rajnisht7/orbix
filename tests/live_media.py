"""Run in a test session with two tracks in one player."""
import asyncio
import os
import sys
import tempfile
from pathlib import Path

from controls import Controls
from server import Host


async def test(folder, player, bus=None):
    async def approve(name, ip):
        return name == "Media test" and ip == "127.0.0.1"

    host = Host(folder, Controls(), approve)
    if bus is not None:
        host.media.mpris = bus
    server = await asyncio.start_server(host.handle, "127.0.0.1", 0, ssl=host.context, limit=1024)
    async with server:
        port = server.sockets[0].getsockname()[1]
        client = await asyncio.create_subprocess_exec(
            "java", "-cp", os.environ["PROBE_CP"], "dev.deskpilot.remote.MediaProbe",
            player, stdin=asyncio.subprocess.PIPE)
        await client.communicate((host.invite("127.0.0.1", port) + "\n").encode())
        host.close()
        assert client.returncode == 0


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        asyncio.run(test(Path(root), sys.argv[1]))
