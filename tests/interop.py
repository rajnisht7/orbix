import asyncio
import os
import tempfile
from pathlib import Path

import qrcode
from server import Host


class Recorder:
    def __init__(self):
        self.commands = []

    def apply(self, msg):
        self.commands.append(msg)
        if msg["type"] != "move":
            return {"type": "state"}


async def test(folder):
    approvals = []

    async def approve(name, ip):
        approvals.append(name)
        return True

    controls = Recorder()
    host = Host(folder, controls, approve)
    server = await asyncio.start_server(host.handle, "127.0.0.1", 0, ssl=host.context)
    async with server:
        qr = folder / "qr.png"
        qrcode.make(host.invite("127.0.0.1", server.sockets[0].getsockname()[1])).save(qr)
        proc = await asyncio.create_subprocess_exec(
            "java", "-cp", os.environ["PROBE_CP"], "dev.deskpilot.remote.Probe", str(qr))
        assert await proc.wait() == 0
        assert approvals == ["Test phone"]
        assert controls.commands == [{"type": "state"}, {"type": "move", "x": 3, "y": -2},
                                     {"type": "mute"}, {"type": "brightness", "value": 72}] * 2
        print("QR, certificate pin, approval, replay rejection, pointer, mute, brightness, stats, disabled power and reconnect passed")


with tempfile.TemporaryDirectory() as folder:
    asyncio.run(test(Path(folder)))
