"""Test Android sync with a temporary Linux clipboard."""
import asyncio
import hashlib
import io
from PIL import Image
from portal import Portal, window_stream
from window_surface import BrowserSurface
from dbus_next import Variant
import os
from pathlib import Path
import secrets
import sys
import tempfile
from unittest.mock import AsyncMock, patch

from clipboard_sync import Preview
from controls import Controls
from server import Host
from media import Player
from types import SimpleNamespace


async def test(folder, command):
    approvals = []

    async def approve(name, address):
        approvals.append((name, address))
        return True

    host = Host(folder, Controls(), None, approve)
    token = secrets.token_urlsafe(32)
    key = hashlib.sha256(token.encode()).hexdigest()
    host.save({key: "Phone"})
    host.set_sharing(key, True)
    host.set_agent(key, True)
    with patch("companion.shutil.which", return_value="/usr/bin/false"):
        host.companion.share(key, "Codex", folder)
    host.mirror.approve = AsyncMock(return_value=True)

    async def start(source):
        assert source.window_quality == "smooth" and not source.control
        if os.getenv("ORBIX_TEST_WINDOW_GL") == "1":
            source.bus = SimpleNamespace(connected=True, disconnect=lambda: None)
            info = {"source_type": Variant("u", 2), "size": Variant("(ii)", [240, 360])}
            source.node, filters = window_stream([(51, info)], "smooth")
            source.size = (0, 0)
            source.rate = 60
            source.call = AsyncMock(side_effect=lambda *args: SimpleNamespace(
                body=[0], unix_fds=[os.open(os.devnull, os.O_RDONLY)]))
            launch = asyncio.create_subprocess_exec

            async def gl_source(*args, **kwargs):
                if args[:3] != ("gst-launch-1.0", "-q", "pipewiresrc"):
                    return await launch(*args, **kwargs)
                assert args[4] == "path=51"
                offset = args.index("!")
                return await launch(*args[:2], "videotestsrc", "is-live=true", "pattern=ball", "!",
                                    "video/x-raw,format=RGBA,width=240,height=360,framerate=60/1",
                                    "!", "glupload", "!", "video/x-raw(memory:GLMemory),format=RGBA",
                                    "!", "identity", *args[offset:], **kwargs)

            with patch("portal.asyncio.create_subprocess_exec", gl_source):
                await source.open_window(info, filters)
            assert source.call.await_count == 3
            return
        frame = io.BytesIO()
        Image.new("RGB", (240, 360), "blue").save(frame, "JPEG")
        source.size = (0, 0)
        source.next_frame = lambda: asyncio.sleep(.05, result=frame.getvalue())

    async def browser(source):
        assert source.kind in ("browser", "window") and not source.control
        frame = io.BytesIO()
        width = 224 if source.kind == "browser" else 320
        Image.new("RGB", (width, 192), "red").save(frame, "JPEG")
        source.latest = frame.getvalue()
        source.ready.set()

    host.set_apps(key, True)
    host.set_network(key, True)
    host.set_power(key, True)
    host.previews[key] = Preview()
    await host.clipboard.put("text", b"Laptop 1")
    server = await asyncio.start_server(host.handle, "127.0.0.1", 0, ssl=host.context, limit=1024)
    props = {"Metadata": {"mpris:length": SimpleNamespace(value=10000000)}, "Position": 9900000}
    playing = Player("test", "Playing", "Film", props, ":1.2")
    ended = Player("test", "Paused", "Film", dict(props, Position=10000000), ":1.2")
    with patch.object(Portal, "start", start), patch.object(BrowserSurface, "start", browser), \
            patch.object(host.media.mpris, "discover", return_value=[playing]), \
            patch.object(host.media.mpris, "describe", return_value=ended), \
            patch("events.active_window", return_value=("Brave", "test")), \
            patch.object(host.keyboard, "open"), patch.object(host.keyboard, "press") as press, \
            patch("desktop.windows", return_value=[]), patch("tasks.open_site", return_value="") as commands, \
            patch("radios.wifi", return_value=(True, [["12345", "Office", False]])), \
            patch("radios.bluetooth", return_value=(True, [["00:11:22:33:44:55", "Headset", False]])), \
            patch("radios.change", return_value="Connected") as change, patch.object(host.controls, "apply", return_value={"type": "state"}):
        await exercise(server, host, key, token, command, change, approvals)
        commands.assert_called_once()
        target, allowed = commands.call_args.args
        assert target == "youtube" and callable(allowed)
        press.assert_called_once()
        assert press.call_args.args[:2] == ("DOWN", 0)


async def exercise(server, host, key, token, command, change, approvals):
    async with server:
        port = server.sockets[0].getsockname()[1]
        address = f"deskpilot1|127.0.0.1|{port}|{host.pin}|{token}"
        proc = await asyncio.create_subprocess_exec(*command, env=dict(os.environ, TEST_ADDRESS=address))
        updated = resumed = False
        try:
            async with asyncio.timeout(180):
                while proc.returncode is None:
                    await asyncio.sleep(.08)
                    content = (await host.clipboard.get())[1]
                    if updated and not resumed and content == b"Copied elsewhere":
                        resumed = True
                        await host.clipboard.put("text", b"Laptop 3")
                    if not updated and content == b"Phone 2":
                        updated = True
                        await host.clipboard.put("text", b"Laptop 2")
            assert proc.returncode == 0 and updated and resumed and not host.syncing
            change.assert_called_once_with("wifi_switch", "12345")
            assert len(host.tasks.history(key)) == 3
            assert approvals == [("Phone", "127.0.0.1")]
            assert any(item[1] == b"Phone 1" for item in host.previews[key].items)
        finally:
            if proc.returncode is None:
                proc.terminate()
            await proc.wait()
            host.close()


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("Supply the Robolectric test command on a disposable display.")
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(test(Path(folder), sys.argv[1:]))
