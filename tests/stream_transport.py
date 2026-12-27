"""Exercise all three stream channels over pinned TLS."""
import asyncio
import hashlib
import os
from pathlib import Path
import secrets
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

from server import Host
from streams import Device


class Output:
    def __init__(self):
        self.data = bytearray()

    def write(self, data):
        self.data.extend(data)

    async def drain(self):
        await asyncio.sleep(0)


async def test(folder):
    host = Host(folder, None, None)
    token = secrets.token_urlsafe(32)
    host.save({hashlib.sha256(token.encode()).hexdigest(): "Phone"})
    prompts = []
    outputs = {}
    ended = set()
    background = asyncio.Event()
    source = None

    async def approve(kind, name, ip):
        assert (name, ip) == ("Phone", "127.0.0.1")
        prompts.append(kind)
        return len(prompts) > 1

    async def start(device):
        nonlocal source
        sink = outputs[device.kind] = Output()
        device.proc = SimpleNamespace(stdin=sink, stdout=asyncio.StreamReader())
        device.proc.stdout.feed_data(bytes([23]) * 3840)
        if device.kind == "listen":
            source = device.proc.stdout

    async def close(device):
        if device.proc:
            ended.add(device.kind)
            if device.kind == "mic":
                background.set()

    host.streams.approve = approve
    server = await asyncio.start_server(host.handle, "127.0.0.1", 0, ssl=host.context)
    async with server:
        address = f"deskpilot1|127.0.0.1|{server.sockets[0].getsockname()[1]}|{host.pin}|{token}"
        with patch.object(Device, "start", start), patch.object(Device, "close", close):
            proc = await asyncio.create_subprocess_exec(
                "java", "-ea", "-cp", os.environ["PROBE_CP"], "dev.deskpilot.remote.StreamProbe",
                stdin=asyncio.subprocess.PIPE)
            try:
                result = asyncio.create_task(proc.communicate((address + "\n").encode()))
                await asyncio.wait_for(background.wait(), 12)
                assert not host.sessions and host.streams.listener in host.devices
                for i in range(101):
                    source.feed_data(bytes([i]) * 1920)
                    await asyncio.sleep(.01)
                await asyncio.wait_for(result, 10)
                async with asyncio.timeout(2):
                    while host.streams.active:
                        await asyncio.sleep(.01)
                assert host.streams.listener is None
                assert proc.returncode == 0
                assert prompts == ["mic", "listen", "mic", "camera"]
                assert outputs["mic"].data == bytes([42]) * 1920
                assert outputs["camera"].data == bytes(640 * 480 * 3 * 3)
                assert ended == {"mic", "camera", "listen"} and not host.streams.active
                print("Stream permissions, background PCM, reconnect, webcam and disconnect passed")
            finally:
                if proc.returncode is None:
                    proc.kill()
                    await proc.wait()
                host.close()


with tempfile.TemporaryDirectory() as folder:
    asyncio.run(test(Path(folder)))
