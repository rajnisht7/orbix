import asyncio
from pathlib import Path
import tempfile
import tkinter as tk
from unittest.mock import patch
from tkinter import ttk

from orbix import Dashboard, main, Host


def children(parent):
    for widget in parent.winfo_children():
        yield widget
        yield from children(widget)


def check():
    buttons = [w for w in children(root) if isinstance(w, ttk.Button)]
    next(w for w in buttons if "Pair a phone" in w.cget("text")).invoke()
    root.update_idletasks()
    seen.extend(w.image.width() for w in children(root) if hasattr(w, "image"))
    async def reconnect():
        approval = asyncio.create_task(active[0].approve_refresh("Phone", "127.0.0.1"))
        await asyncio.sleep(.05)
        dialog = next(w for w in children(root) if isinstance(w, tk.Toplevel)
                      and w.title() == "Reconnect · Orbix")
        next(w for w in children(dialog) if isinstance(w, ttk.Button) and w.cget("text") == "Allow").invoke()
        return await approval

    checks.append(asyncio.create_task(reconnect()))
    checks[-1].add_done_callback(lambda task: root.tk.call(root.protocol("WM_DELETE_WINDOW")))


async def dashboard(folder):
    window = tk.Tk()
    host = Host(folder, None, None)
    ui = Dashboard(window, host, "127.0.0.1")
    window.update()
    assert ui.empty.winfo_ismapped()
    host.save({"abcdef": "Test phone", "bbbbbb": "Second"})
    host.sessions[1] = "abcdef"
    ui.update()
    window.update()
    assert ui.detail.winfo_ismapped() and not ui.empty.winfo_ismapped()
    for switch in ui.switches:
        switch.event_generate("<Button-1>", x=5, y=5)
    assert all("abcdef" in group for group in (host.apps, host.sharing, host.network, host.agents, host.power))
    ui.open_clip.invoke()
    ui.viewer.view.update("text", "नमस्ते".encode())
    ui.update()
    window.update()
    assert ui.viewer.text.get("1.0", "end-1c") == "नमस्ते"
    ui.viewer.sync.event_generate("<Button-1>", x=6, y=6)
    assert "abcdef" in host.syncing
    previous = ui.viewer.view.ticket
    host.sessions.clear()
    ui.update()
    assert ui.viewer.offline and not host.previews
    host.sessions[1] = "abcdef"
    ui.update()
    assert ui.viewer.view.ticket != previous
    host.set_sharing("abcdef", False)
    ui.update()
    assert ui.viewer is None and not host.previews and not host.syncing
    window.destroy()


active, checks = [], []


def capture_host(*args):
    host = Host(*args)
    active.append(host)
    return host


seen = []
root = tk.Tk()
root.after(150, check)
with patch("orbix.tk.Tk", return_value=root), patch("orbix.Host", side_effect=capture_host):
    asyncio.run(main("127.0.0.1", 0))
assert checks[0].result()
assert seen and seen[0] > 200
with tempfile.TemporaryDirectory() as folder:
    asyncio.run(dashboard(Path(folder)))
print("Dashboard, device controls, clipboard viewer, revocation and pairing QR passed")
