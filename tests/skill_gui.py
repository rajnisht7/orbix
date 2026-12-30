"""Run only in a disposable X server. Drive real dashboard consent and stdio tools."""
import asyncio
import base64
import hashlib
import io
import os
from pathlib import Path
import ssl
import sys
import tempfile
import tkinter as tk
from tkinter import ttk
from unittest.mock import AsyncMock, patch

from mcp import Client, StdioServerParameters
from PIL import Image
from orbix import Dashboard
from server import Host, read, send
from skill_matrix import Controls, SCRIPT


def find(root, text):
    for child in root.winfo_children():
        if isinstance(child, ttk.Button) and child.cget("text") == text:
            return child
        found = find(child, text)
        if found:
            return found


async def run(home):
    root = tk.Tk()
    device = Controls()
    device.log = []
    device.levels = dict(volume=12, brightness=51, muted=False)
    host = Host(home / ".config/orbix", device, None)
    token = "Z" * 43
    owner = hashlib.sha256(token.encode()).hexdigest()
    host.save({owner: "Fixture"})
    host.set_agent(owner, True)
    host.set_apps(owner, True)
    host.notifications.enabled.add(owner)
    service = await asyncio.start_server(host.handle, "127.0.0.1", 0, ssl=host.context)
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    tls.check_hostname = False
    tls.verify_mode = ssl.CERT_NONE
    reader, writer = await asyncio.open_connection("127.0.0.1", service.sockets[0].getsockname()[1],
                                                    ssl=tls)
    assert hashlib.sha256(writer.get_extra_info("ssl_object").getpeercert(True)).hexdigest() == host.pin
    await send(writer, {"token": token, "channel": "notifications"})
    assert (await read(reader))["op"] == "ready"
    ui = Dashboard(root, host, "127.0.0.1")

    async def pump():
        while True:
            ui.update()
            root.update()
            await asyncio.sleep(.01)

    async def click(text):
        async with asyncio.timeout(5):
            while True:
                widget = find(root, text)
                if widget and widget.winfo_ismapped():
                    widget.invoke()
                    return
                await asyncio.sleep(.02)

    async def enable(choice):
        await click("MCP")
        await click(choice)
        async with asyncio.timeout(5):
            while not host.skill.owner:
                await asyncio.sleep(.01)

    params = StdioServerParameters(command=sys.executable, args=["-I", str(SCRIPT)],
                                   env={"HOME": str(home), "PATH": os.environ["PATH"]})
    update = asyncio.create_task(pump())
    try:
        async with Client(params) as client:
            async def call(op, *, button=None, error=False, **args):
                task = asyncio.create_task(client.call_tool("orbix_" + op, args))
                if button:
                    await click(button)
                result = await task
                assert bool(result.is_error) == error, (op, result.content[0].type)
                if error and op == "prepare" and args["steps"] == []:
                    assert "Read-only" in result.content[0].text
                if op == "screenshot" and not error:
                    image = Image.open(io.BytesIO(base64.b64decode(result.content[0].data)))
                    assert image.width >= 770 and image.format == "JPEG"
                return result.structured_content

            await call("discover", error=True)
            await enable("Read only")
            assert (await call("discover"))["mode"] == "read-only"
            await call("prepare", steps=[], error=True)
            await click("Stop MCP")
            await enable("Review requests")
            await call("routines", error=True)
            assert (await call("discover"))["phoneAlerts"]
            with patch("observations.inspect", AsyncMock(return_value={"installed": True})):
                assert (await call("observe", kind="browser", target="brave"))["installed"]
            await call("prepare", steps=[dict(action="volume", value="10", extra=True)], error=True)
            draft = await call("prepare", steps=[dict(action="volume", value="30")])
            assert (await call("run", ticket=draft["ticket"], button="Deny"))["state"] == "denied"
            assert not device.log
            host.routines.handle(owner, dict(op="routine_save", name="Quiet", confirmed=True,
                                 action="volume", value="34", trigger="", at=""))
            routine, = (await call("routines"))["routines"]
            draft = await call("prepare_routine", id=routine["id"], revision=routine["revision"])
            await call("run", ticket=draft["ticket"], button="Allow once")
            while (await call("result", ticket=draft["ticket"]))["state"] in ("pending", "running"):
                await asyncio.sleep(.02)
            assert device.log == [("volume", 34)]
            draft = await call("prepare", steps=[dict(action="mute_on")], delay=90)
            await call("run", ticket=draft["ticket"], button="Allow once")
            assert (await call("cancel", ticket=draft["ticket"]))["state"] == "cancelled"
            draft = await call("prepare_alert", title="Build", body="Tests passed")
            await call("run", ticket=draft["ticket"], button="Allow once")
            packet = await asyncio.wait_for(read(reader), 3)
            assert packet["body"] == "Tests passed" and packet["op"] == "post"
            await call("screenshot", button="Allow once")
            await call("page", private_session="unknown", error=True)
            await call("page_input", observation="unknown", action="tap", error=True)
            await click("Stop MCP")
            await call("discover", error=True)
            print("Dashboard, MCP, fresh consent, cancellation, X11 capture and TLS phone alert passed")
    finally:
        update.cancel()
        await asyncio.gather(update, return_exceptions=True)
        writer.close()
        service.close()
        host.close()
        root.destroy()


if __name__ == "__main__":
    if not __debug__ or os.environ.get("ORBIX_TEST_DISPLAY") != "isolated":
        raise SystemExit("Run with assertions on a disposable X display only")
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(asyncio.wait_for(run(Path(folder)), 40))
