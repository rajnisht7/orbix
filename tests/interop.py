import asyncio
import base64
import os
import random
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


def fixtures(folder):
    # These masks and payloads confused ZXing's camera detector.
    seeds = range(2052) if os.getenv("ORBIX_QR_MATRIX") == "1" else (48, 135, 180, 222)
    for seed in seeds:
        rng = random.Random(seed)
        port = rng.randint(30000, 60000)
        pin = rng.randbytes(32).hex()
        ticket = base64.urlsafe_b64encode(rng.randbytes(32)).decode().rstrip("=")
        payload = f"deskpilot1|127.0.0.1|{port}|{pin}|{ticket}"
        path = folder / f"{seed}.png"
        code = qrcode.QRCode(box_size=10 if seed % 2 else 5)
        code.add_data(payload)
        code.make_image().save(path)
        yield str(path)
        yield payload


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
            "java", "-cp", os.environ["PROBE_CP"], "dev.deskpilot.remote.Probe", str(qr), *fixtures(folder))
        assert await proc.wait() == 0
        assert approvals == ["Test phone"]
        assert controls.commands == [{"type": "state"}, {"type": "move", "x": 3, "y": -2},
                                     {"type": "mute"}, {"type": "brightness", "value": 72}] * 2
        print("QR, certificate pin, approval, replay rejection, pointer, mute, brightness, stats, disabled power and reconnect passed")


with tempfile.TemporaryDirectory() as folder:
    asyncio.run(test(Path(folder)))
