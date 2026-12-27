"""Run the Android planner against a Linux host over TLS."""
import asyncio
import hashlib
import os
from pathlib import Path
import secrets
import tempfile

from unittest.mock import Mock, patch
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
            self.enable()
        return self.state()


async def test(folder):
    mixer = Mixer()
    host = Host(folder, mixer, None)
    token = secrets.token_urlsafe(32)
    key = hashlib.sha256(token.encode()).hexdigest()
    host.save({key: "Test"})
    host.set_agent(key, True)
    mixer.enable = lambda: host.set_apps(key, True)
    host.continuity.enabled.add(key)
    host.keyboard = Mock()
    rows = [("Video - YouTube", "Firefox", "1", True)]
    host.keyboard.press.side_effect = lambda *args: rows.clear()

    async def query(title, target, allowed):
        assert allowed()
        if target is None:
            return [(title, 1, True, ("bus", "path"))]
        if target == "url":
            return "https://www.youtube.com/watch?v=12345678901"
        return target == ("bus", "path")

    server = await asyncio.start_server(host.handle, "127.0.0.1", 0, ssl=host.context)
    async with server:
        address = f"deskpilot1|127.0.0.1|{server.sockets[0].getsockname()[1]}|{host.pin}|{token}"
        proc = await asyncio.create_subprocess_exec(
            "java", "-ea", "-cp", os.environ["PROBE_CP"], "dev.deskpilot.remote.AgentProbe",
            stdin=asyncio.subprocess.PIPE)
        try:
            with (patch("desktop.windows", return_value=rows), patch("pages.windows", return_value=rows),
                  patch("tabs.query", query), patch("browse.shutil.which", return_value="/usr/bin/brave"),
                  patch("browse.start", return_value="Requested") as launch):
                await asyncio.wait_for(proc.communicate((address + "\n").encode()), 20)
                assert proc.returncode == 0
                assert launch.call_args.args[0] == ["/usr/bin/brave", "--incognito",
                                                   "https://www.youtube.com/results?search_query=tmkoc"]
                assert host.keyboard.press.call_count == 1 and host.keyboard.press.call_args.args[:2] == ("W", 1)
                assert "tmkoc" not in host.tasks.path.read_text()
                assert host.continuity.get(key)["saved"] == ["https://example.org/?a=2&b=3"]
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
