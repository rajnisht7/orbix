"""Exercise two players on an isolated PulseAudio server and a simulated KWin desktop."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import secrets
import socket
import struct

from phone_browser import profile_name
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

import display_audio
from portal import Portal
from server import Host
from streams import pactl


async def pulse(folder):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    cookie = folder / "cookie"
    cookie.write_bytes(secrets.token_bytes(256))
    os.environ.update(PULSE_SERVER=f"tcp:127.0.0.1:{port}", PULSE_COOKIE=str(cookie),
                      XDG_RUNTIME_DIR=str(folder), HOME=str(folder))
    config = folder / "test.pa"
    config.write_text(f"load-module module-native-protocol-tcp listen=127.0.0.1 port={port} auth-cookie={cookie}\n"
                      "load-module module-null-sink sink_name=internal rate=48000 channels=2\n"
                      "set-default-sink internal\n")
    return await asyncio.create_subprocess_exec("pulseaudio", "-nF", str(config), "--disable-shm",
        "--use-pid-file=no", "--exit-idle-time=-1", stderr=asyncio.subprocess.DEVNULL)


async def verify_laptop():
    proc = await asyncio.create_subprocess_exec("parec", "--device=internal.monitor", "--raw",
            "--channels=2", "--rate=48000", "--format=s16le", "--latency-msec=30",
            stdout=asyncio.subprocess.PIPE)
    try:
        async with asyncio.timeout(3):
            for _ in range(20):
                samples = await proc.stdout.readexactly(19200)
                pairs = list(struct.iter_unpack("<hh", samples))
                assert not any(right for _, right in pairs), "Phone sound leaked to laptop"
                if any(left for left, _ in pairs):
                    return
            raise AssertionError("Laptop silent")
    finally:
        if proc.returncode is None:
            proc.terminate()
        await proc.communicate()


async def player(folder, channel, label=None):
    data = folder / str(channel)
    sample = b"\x00\x10\x00\x00" if channel == 0 else b"\x00\x00\x00\x10"
    data.write_bytes((sample * 48 + bytes(192)) * 24000)
    with data.open("rb") as source:
        return await asyncio.create_subprocess_exec("pacat", "-p", "--raw", "--rate=48000",
            "--channels=2", "--latency-msec=30", stdin=source,
            env=dict(os.environ, PULSE_PROP=f"orbix.display={label} module-stream-restore.id=sink-input-by-orbix:{label}") if label else None)


async def run(folder, tasks):
    tasks.append(await pulse(folder))
    async with asyncio.timeout(5):
        while True:
            await asyncio.sleep(.1)
            try:
                if await pactl("get-default-sink") == "internal":
                    break
            except RuntimeError:
                pass
    host = Host(folder, None, None)
    token = secrets.token_urlsafe(32)
    digest = hashlib.sha256(token.encode()).hexdigest()
    label = profile_name(digest)
    tasks.append(await player(folder, 0))
    tasks.append(await player(folder, 1, label))
    pc, phone = tasks[-2:]
    verified = asyncio.Event()
    host.save({digest: "Test"})
    host.set_approvals(digest, {"mirror", "listen"})
    screens = ["eDP-1"]
    output = "Virtual-Orbix"

    async def start(source):
        screens.append(output)
        source.bus = SimpleNamespace(connected=True, disconnect=lambda: None)
        source.size = [1280, 720]
        source.latest = b"frame"
        source.frame_ready.set()

    async def kwin(audio_outputs, changed=None):
        if not changed:
            return screens, []
        rows = [[pc.pid, screens[0], "brave", "PQR"], [phone.pid, output, label, "ABC"]]
        changed(json.dumps({"rows": [screens, rows]}))
        while "listen" not in host.streams.ready:
            await asyncio.sleep(.02)
        await asyncio.sleep(2)
        assert await pactl("get-default-sink") == "internal"
        assert len({r.split()[1] for r in (await pactl("list", "short", "sink-inputs")).splitlines()}) == 2
        inputs = json.loads(await pactl("--format=json", "list", "sink-inputs"))
        assert sum(row["properties"].get("orbix.display") == label for row in inputs) == 1
        await verify_laptop()
        verified.set()
        changed(json.dumps({"rows": [screens, rows + [[phone.pid, screens[0]]]]}))
        await asyncio.sleep(3)
        assert len({r.split()[1] for r in (await pactl("list", "short", "sink-inputs")).splitlines()}) == 1
        changed(json.dumps({"rows": [screens, rows]}))
        await asyncio.Future()

    server = await asyncio.start_server(host.handle, "127.0.0.1", 0, ssl=host.context)
    async with server, asyncio.timeout(55):
        address = f"deskpilot1|127.0.0.1|{server.sockets[0].getsockname()[1]}|{host.pin}|{token}"
        with patch.object(Portal, "start", start), patch.object(display_audio, "kwin", kwin), \
                patch.dict(os.environ, XDG_SESSION_TYPE="wayland", XDG_CURRENT_DESKTOP="KDE"):
            client = await asyncio.create_subprocess_exec(
                "java", "-ea", "-cp", os.environ["PROBE_CP"], "dev.deskpilot.remote.SpeakerProbe",
                stdin=asyncio.subprocess.PIPE)
            tasks.append(client)
            await client.communicate((address + "\n").encode())
            assert client.returncode == 0 and verified.is_set()
            while host.streams.active:
                await asyncio.sleep(.02)
            assert await pactl("get-default-sink") == "internal"
            assert "orbix_display_" not in await pactl("list", "short", "sinks")
            assert len((await pactl("list", "short", "sink-inputs")).splitlines()) == 2
            host.close()


async def test():
    with tempfile.TemporaryDirectory() as folder:
        tasks = []
        try:
            await run(Path(folder), tasks)
        finally:
            for proc in reversed(tasks):
                if proc.returncode is None:
                    proc.terminate()
                    await proc.wait()


if __name__ == "__main__":
    asyncio.run(test())
