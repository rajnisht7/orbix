"""Use the phone protocol with a real X display and TLS server."""
import asyncio
import hashlib
import os
from pathlib import Path
import secrets
import tempfile
import tkinter as tk

from discovery import Discovery
from server import Host
import mirror


async def test(folder):
    root = tk.Tk()
    root.overrideredirect(True)
    root.geometry(f"{root.winfo_screenwidth()}x{root.winfo_screenheight()}+0+0")
    events = []
    root.bind("<ButtonPress>", lambda event: events.append(event.num))
    root.bind("<MouseWheel>", lambda event: events.append(5 if event.delta < 0 else 4))
    root.bind("<KeyPress>", lambda event: events.append(event.keysym))
    root.update()
    root.focus_force()
    host = Host(folder, None, None)
    token = secrets.token_urlsafe(32)
    key = hashlib.sha256(token.encode()).hexdigest()
    host.save({key: "Test"})
    host.set_apps(key, True)
    host.set_agent(key, True)
    approvals = []
    grants = [False, True, True]
    focused = []
    changes = asyncio.Queue()

    async def watch_focus(changed):
        while True:
            changed(await changes.get())

    mirror.watch_focus = watch_focus

    async def windows(target=""):
        if target:
            focused.append(target)
            changes.put_nowait("Konsole")
        else:
            changes.put_nowait("Firefox")
        return [(f"Window {i}", "Firefox", f"id-{i}", i == 0) for i in range(80)]

    mirror.windows = windows

    async def approve(name, address, computer=False):
        if computer:
            approvals.append(True)
            return True
        assert name == "Test" and address == "127.0.0.1"
        return grants.pop(0)

    host.mirror.approve = approve
    discovery = Discovery(lambda: host.devices)
    await discovery.start_server(0)
    port = discovery.transport.get_extra_info("sockname")[1]
    server = await asyncio.start_server(host.handle, "127.0.0.1", 0, ssl=host.context)
    async with server:
        discovery.endpoint = server.sockets[0].getsockname()
        old = f"deskpilot1|127.0.0.2|47832|{host.pin}|{token}"
        proc = await asyncio.create_subprocess_exec(
            "java", "-ea", "-cp", os.environ["PROBE_CP"], "dev.deskpilot.remote.MirrorProbe",
            stdin=asyncio.subprocess.PIPE)
        try:
            await asyncio.wait_for(proc.communicate(f"{old}\n{port}\n".encode()), 20)
            assert proc.returncode == 0
            root.update()
            assert not grants and host.mirror.task is None
            assert focused == ["id-79"]
            assert approvals == [True]
            assert events[:5] == [1, "Shift_L", "H", "i", "Shift_L"], events
            assert events[5] in ("!", "exclam") and events[6] == "Return", events
            assert events[7:] == [1, 3, 5, "Control_L", "Next", "Control_L", "Prior", "Alt_L", "Tab", 1], events
            print("Signed rediscovery, pinned TLS, X11 frames, consent, input and disconnect passed")
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
            discovery.close()
            host.close()
            root.destroy()


with tempfile.TemporaryDirectory() as folder:
    asyncio.run(test(Path(folder)))
