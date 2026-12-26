"""Run the Android planner against a Linux host over TLS."""
import asyncio
import hashlib
import os
from pathlib import Path
import secrets
import tempfile

from server import Host


class Mixer:
    def __init__(self):
        self.level = 60
        self.muted = False
        self.changes = []

    def state(self):
        return dict(type="state", volume=self.level, muted=self.muted)

    def apply(self, message):
        if message["type"] != "state":
            self.changes.append(message["type"])
        if message["type"] == "volume":
            self.level = message["value"]
        if message["type"] == "set_mute":
            self.muted = message["value"]
        return self.state()


async def test(folder):
    mixer = Mixer()
    host = Host(folder, mixer, None)
    token = secrets.token_urlsafe(32)
    key = hashlib.sha256(token.encode()).hexdigest()
    host.save({key: "Test"})
    host.set_agent(key, True)
    server = await asyncio.start_server(host.handle, "127.0.0.1", 0, ssl=host.context)
    async with server:
        address = f"deskpilot1|127.0.0.1|{server.sockets[0].getsockname()[1]}|{host.pin}|{token}"
        proc = await asyncio.create_subprocess_exec(
            "java", "-ea", "-cp", os.environ["PROBE_CP"], "dev.deskpilot.remote.AgentProbe",
            stdin=asyncio.subprocess.PIPE)
        try:
            await asyncio.wait_for(proc.communicate((address + "\n").encode()), 20)
            assert proc.returncode == 0
            assert mixer.changes == ["volume", "set_mute"]
            assert mixer.level == 45 and mixer.muted
            print("Agent discovery, planning, verification and history passed over TLS")
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
            host.close()


with tempfile.TemporaryDirectory() as folder:
    asyncio.run(test(Path(folder)))
