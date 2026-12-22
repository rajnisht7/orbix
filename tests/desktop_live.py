"""Use a test X11 session with a window manager, xmessage and wmctrl."""
import asyncio
import hashlib
import os
from pathlib import Path
import secrets
import subprocess
import tempfile
from unittest.mock import Mock
from keyboard import CODES

from server import Host
from controls import Controls


async def run(root):
    data = root / "share"
    os.environ.update(XDG_CONFIG_HOME=str(root / ".config"),
                      XDG_DATA_HOME=str(data), XDG_DATA_DIRS="/usr/share",
                      XDG_CURRENT_DESKTOP="Test")
    apps = data / "applications"
    apps.mkdir(parents=True)
    for number in range(205):
        (apps / f"{number}.desktop").write_text(
            f"[Desktop Entry]\nType=Application\nName=Test {number} 🎵\nExec=true\n")
    (apps / "probe.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=Launch test\nExec=xmessage -timeout 18 -title Launched Test\n")
    processes = [subprocess.Popen(["xmessage", "-title", "Window One", "Test"]),
                 subprocess.Popen(["/usr/bin/python3", "tests/notebook.py", str(root)])]
    host = Host(root / ".config/deskpilot", Controls(), None)
    host.keyboard.device = Mock()
    token = secrets.token_urlsafe(32)
    digest = hashlib.sha256(token.encode()).hexdigest()
    host.save({digest: "Test"})
    host.set_apps(digest, True)
    server = await asyncio.start_server(host.handle, "127.0.0.1", 0, ssl=host.context, limit=1024)
    try:
        async with server:
            async with asyncio.timeout(10):
                while not (root / "ready").exists():
                    await asyncio.sleep(.05)
            port = server.sockets[0].getsockname()[1]
            address = f"deskpilot1|127.0.0.1|{port}|{host.pin}|{token}"
            proc = await asyncio.create_subprocess_exec(
                "java", "-cp", os.environ["PROBE_CP"], "dev.deskpilot.remote.DesktopProbe",
                stdin=asyncio.subprocess.PIPE)
            await proc.communicate((address + "\n").encode())
            assert proc.returncode == 0
            await asyncio.sleep(.15)
            assert (root / "selected").read_text() == "0:2"
            writes = [c.args[1:] for c in host.keyboard.device.write.call_args_list]
            assert writes == [(CODES[k], v) for k, v in [("LEFTCTRL", 1), ("C", 1), ("C", 0), ("LEFTCTRL", 0)]]
            active = subprocess.check_output(["xprop", "-root", "_NET_ACTIVE_WINDOW"], text=True).split()[-1]
            assert "Window 0 - Chromium" in subprocess.check_output(["xprop", "-id", active, "WM_NAME"], text=True)
            print("Actual focused window verified")
    finally:
        host.close()
        for process in processes:
            process.terminate()
            process.wait()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(run(Path(tmp)))
