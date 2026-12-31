"""Exercise both features over paired TLS with a simulated portal and CLI peers."""

import asyncio
import io
from pathlib import Path
import ssl
import sys
import tempfile
from unittest.mock import AsyncMock, Mock, patch

from PIL import Image
from dbus_next import Variant
from portal import PROFILES, Portal, window_stream
from server import Host, read, send


async def wait(check):
    async with asyncio.timeout(5):
        while not check():
            await asyncio.sleep(0.001)


async def windows(host, connect, token):
    host.mirror.approve = AsyncMock(return_value=False)
    reader, writer = await connect(token, "window", "smooth")
    assert "declined" in (await read(reader))["error"]
    writer.close()
    await wait(lambda: not host.mirror.task)
    host.mirror.approve.return_value = True
    async def broken(source):
        source.failure = "scale"
        source.diagnostic = b"local path /home/test/window\x00"
        source.window_log.append(source.capture_details("direct"))
        raise RuntimeError("Window scaling failed")

    with patch.object(Portal, "start", broken):
        reader, writer = await connect(token, "window", "smooth")
        assert await read(reader) == {"error": "Window scaling failed"}
        writer.close()
        await wait(lambda: not host.mirror.task)
        assert host.mirror.window_error == "Window scaling failed\n\ndirect (scale)\nlocal path /home/test/window"

    frames = asyncio.Queue(1)

    async def start(source):
        assert not source.control and not source.restore_path
        source.size = (0, 0)
        source.next_frame = frames.get

    with patch.object(Portal, "start", start):
        for profile, (limit, _, _, quality) in PROFILES.items():
            reader, writer = await connect(token, "window", profile)
            assert await read(reader) == dict(control=False, live=True, window=profile)
            assert host.mirror.window_error is None
            for n in range(1, 685):
                info = dict(source_type=Variant("u", 2))
                node, args = window_stream([(n, info)], profile)
                assert node == n and f"quality={quality}" in args and "leaky=downstream" in args
                assert any(f"width=[2,{limit}]" in arg for arg in args)
                wrong = [{}, dict(source_type=Variant("u", 1)), dict(source_type=Variant("u", 4))]
                try:
                    window_stream([(n, wrong[n % 3])], profile)
                except RuntimeError:
                    pass
                else:
                    raise AssertionError("Accepted an unverified source")
                size = (42 + n % 113, 35 + n % 79)
                out = io.BytesIO()
                Image.new("RGB", size, (n % 255, n // 3, 72)).save(out, "JPEG", quality=quality)
                await frames.put(out.getvalue())
                head = await read(reader)
                packet = await reader.readexactly(head["size"])
                assert packet == out.getvalue() and Image.open(io.BytesIO(packet)).size == size
                await send(writer, dict(op="ack"))
            await send(writer, dict(op="windows"))
            assert "error" in await read(reader)
            assert await reader.read(1) == b""
            writer.close()
            await wait(lambda: not host.mirror.task)
    print("2052 Live Window source, rejection, JPEG, resize and ACK cases passed", flush=True)


async def agents(host, root, reader, writer, owner):
    serial = 0

    async def request(op, **fields):
        nonlocal serial
        serial += 1
        await send(writer, dict(type="companion", serial=serial, op=op, **fields))
        reply = await read(reader)
        assert reply["serial"] == serial
        return reply

    assert "error" in await request("list")
    host.set_agent(owner, True)
    peer = root / "agent"
    peer.write_text(
        f"#!{sys.executable}\n" + Path(__file__).with_name("companion_fixture.py").read_text()
    )
    peer.chmod(0o700)
    for engine, offset in [("Codex", 0), ("Claude Code", 1026)]:
        with patch("companion.shutil.which", return_value=str(peer)):
            session = host.companion.share(owner, engine, root)
        uid = session.id
        assert (await request("list"))["rows"][0]["id"] == uid
        for n in range(offset, offset + 1026):
            text = f"Review module {n % 17} · बदलाव {n}"
            before = session.revision
            assert (await request("send", id=uid, revision=before, text=text))["state"] == "Running"
            assert "error" in await request("send", id=uid, revision=before, text=text)
            await wait(lambda: session.state != "Running")
            data = await request("get", id=uid)
            assert data["state"] == "Needs input", data
            answer = [f"Choose target {n}", "allow", "deny"][n % 3]
            assert (answer if data["input"] else text) in data["question"]
            fields = dict(id=uid, revision=data["revision"], text=answer)
            assert "error" in await request("answer", ticket="expired", **fields)
            assert (await request("answer", ticket=data["ticket"], **fields))["state"] == "Running"
            assert "error" in await request("answer", ticket=data["ticket"], **fields)
            await wait(lambda: session.state != "Running")
            done = await request("get", id=uid)
            assert done["state"] == "Completed" and done["log"].endswith("Done " + text), done
            if engine == "Codex":
                assert done["diff"] == "+" + text and done["usage"] == f"{n} tokens"
            else:
                assert done["usage"] == "$%.4f" % (n / 10000)
            assert (await request("get", id=uid, revision=done["revision"]))["unchanged"]
        await request("send", id=uid, revision=session.revision, text="Pending 51")
        await wait(lambda: session.pending)
        assert (await request("stop", id=uid))["state"] == "Stopped"
        await asyncio.gather(session.job, return_exceptions=True)
        assert session.proc.returncode is not None
        host.companion.remove(uid)
        assert "error" in await request("get", id=uid)
    print(
        "2052 Companion turns with real subprocess pipes, simulated CLI decisions and paired TLS passed"
    )


async def main(root):
    host = Host(root, Mock(), AsyncMock(return_value=True))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_verify_locations(cafile=str(root / "identity.pem"))

    async def connect(token, channel="control", profile=None):
        r, w = await asyncio.open_connection("127.0.0.1", port, ssl=context, server_hostname="Orbix")
        await send(w, dict(token=token, channel=channel, profile=profile, name="Test phone"))
        return r, w

    async with await asyncio.start_server(
        host.handle, "127.0.0.1", 0, ssl=host.context, limit=8192
    ) as server:
        port = server.sockets[0].getsockname()[1]
        reader, writer = await connect(host.invite("127.0.0.1", port).split("|")[-1])
        try:
            await windows(host, connect, (await read(reader))["token"])
            await agents(host, root, reader, writer, next(iter(host.devices)))
        finally:
            host.close()
            writer.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(main(Path(folder)))
