import asyncio
import socket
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
        assert await approval

        def close(choice):
            root.tk.call(root.protocol("WM_DELETE_WINDOW"))
            next(w for w in children(root) if isinstance(w, ttk.Button) and w.cget("text") == choice).invoke()

        close("Cancel")
        assert root.state() != "withdrawn"
        close("Background")
        assert root.state() == "withdrawn"
        await main("127.0.0.1", 0, True)
        await asyncio.sleep(.35)
        assert root.state() == "withdrawn"
        await main("127.0.0.1", 0)
        await asyncio.sleep(.4)
        assert len(active) == 1 and root.state() != "withdrawn"
        mode = asyncio.create_task(active[0].mirror.approve("Phone", "127.0.0.1"))
        await asyncio.sleep(.08)
        next(w for w in children(root) if isinstance(w, ttk.Button) and w.cget("text") == "Share").invoke()
        assert await mode is False
        assert not any(isinstance(w, tk.Toplevel) and w.title() == "Mirror · Orbix" for w in children(root))
        active[0].mirror.dismiss()
        for scope, save, choice, expected in [("window", True, "Allow", "remember"),
                                              ("window", True, "Deny", None), (True, False, "Allow", True),
                                              ("tab", True, "Allow", "remember"),
                                              (True, True, "Deny", None)]:
            decision = asyncio.create_task(active[0].mirror.approve("Phone", "127.0.0.1", scope))
            await asyncio.sleep(.08)
            dialog = next(w for w in children(root) if isinstance(w, tk.Toplevel) and w.title() ==
                          ("Live Window · Orbix" if scope == "window" else "Mirror · Orbix"))
            if save:
                next(w for w in children(dialog) if isinstance(w, tk.Checkbutton)).invoke()
            next(w for w in children(dialog) if isinstance(w, ttk.Button) and w.cget("text") == choice).invoke()
            assert await decision == expected
        for scope, touch, choice, expected in [("extend", False, "Allow", False),
                                                ("extend_touch", False, "View only", False),
                                                ("extend_touch", True, "Allow touch", True),
                                                ("extend_touch", True, "Deny", None)]:
            decision = asyncio.create_task(active[0].mirror.approve("Phone", "127.0.0.1", scope))
            await asyncio.sleep(.08)
            dialog = next(w for w in children(root) if isinstance(w, tk.Toplevel)
                          and w.title() == "Second monitor · Orbix")
            boxes = [w for w in children(dialog) if isinstance(w, tk.Checkbutton)]
            assert not boxes
            next(w for w in children(dialog) if isinstance(w, ttk.Button) and w.cget("text") == choice).invoke()
            assert await decision is expected
            assert not dialog.winfo_exists()
        streams = active[0].streams
        for kind, choice in (("listen", "Allow"), ("camera", "Deny"), ("mic", "Allow")):
            decision = asyncio.create_task(streams.approve(kind, "Phone", "127.0.0.1"))
            await asyncio.sleep(.08)
            next(w for w in children(root) if isinstance(w, ttk.Button) and w.cget("text") == choice).invoke()
            assert await decision == (choice == "Allow")
            if choice == "Allow":
                assert not any(isinstance(w, tk.Toplevel) and w.title().endswith(" · Orbix") for w in children(root))
            streams.dismiss(kind)
        with patch("orbix.cameras", return_value={"/dev/video12": "Virtual output"}):
            decision = asyncio.create_task(streams.approve("camera", "Phone", "127.0.0.1"))
            await asyncio.sleep(.08)
            next(w for w in children(root) if isinstance(w, ttk.Button) and w.cget("text") == "Allow").invoke()
            assert await decision == "/dev/video12"
            streams.dismiss("camera")
        return True

    checks.append(asyncio.create_task(reconnect()))
    def quit_app(task):
        root.tk.call(root.protocol("WM_DELETE_WINDOW"))
        next(w for w in children(root) if isinstance(w, ttk.Button) and w.cget("text") == "Quit").invoke()

    checks[-1].add_done_callback(quit_app)


async def dashboard(folder):
    window = tk.Tk()
    host = Host(folder, None, None)
    ui = Dashboard(window, host, "127.0.0.1")
    ui.ip = "127.0.0.1"
    window.update()
    assert ui.empty.winfo_ismapped()
    window.geometry("770x604")
    window.update()
    ui.invite()
    window.update()
    ticket = host.ticket
    ui.invite()
    assert ticket and host.ticket == ticket
    assert ui.qr.winfo_toplevel() is window and ui.qr.winfo_ismapped()
    assert not any(isinstance(w, tk.Toplevel) for w in children(window))
    cancel = next(w for w in children(ui.pair) if isinstance(w, ttk.Button))
    assert cancel.winfo_rooty() + cancel.winfo_height() <= window.winfo_rooty() + window.winfo_height()
    cancel.invoke()
    assert ui.pair is None and host.ticket is None
    ui.invite()
    assert host.ticket != ticket
    host.expires = 0
    ui.update()
    assert ui.pair is None and host.ticket is None
    window.geometry("880x670")
    host.save({"abcdef": "Test phone", "bbbbbb": "Second"})
    host.sessions[1] = "abcdef"
    ui.update()
    window.update()
    assert ui.detail.winfo_ismapped() and not ui.empty.winfo_ismapped()
    from automation_matrix import Writer
    from notifications import Session
    from orbix import NotificationWindow
    view = NotificationWindow(window, host, "abcdef")
    channel = host.notifications.sessions["abcdef"] = Session(Writer())
    host.notifications.enabled.add("abcdef")
    view.refresh()
    assert "Connected" in view.state.cget("text")
    assert not any(isinstance(child, (tk.Entry, tk.Listbox)) for child in children(view.win))
    assert not channel.writer.data
    host.notifications.close()
    view.win.destroy()
    ui.policy_tab.invoke()
    window.geometry("770x604")
    window.update()

    def toggle(rule):
        ui.rules[rule].event_generate("<Button-1>", x=5, y=5)
        window.update()

    assert not ui.rules["control"].winfo_ismapped()
    toggle("all")
    assert not ui.rules["computer"].state
    toggle("computer")
    assert "computer" in host.approvals["abcdef"]
    toggle("computer")
    assert "computer" not in host.approvals["abcdef"]
    assert ui.rules["mirror"].state and not ui.rules["control"].state
    assert ui.rules["control"].winfo_ismapped()
    assert ui.rules["restore"].winfo_ismapped()
    assert ui.rules["window"].state
    toggle("window")
    assert "window" not in host.load_approvals()["abcdef"]
    toggle("window")
    assert "window" in host.load_approvals()["abcdef"]
    toggle("restore")
    assert "restore" in host.load_approvals()["abcdef"]
    toggle("control")
    assert "control" in host.approvals["abcdef"]
    toggle("mic")
    assert not ui.rules["all"].state
    ui.devices.selection_set("bbbbbb")
    window.update()
    assert not any(s.state for s in ui.rules.values())
    ui.devices.selection_set("abcdef")
    window.update()
    toggle("mirror")
    assert "control" not in host.approvals["abcdef"]
    toggle("all")
    toggle("all")
    assert not host.approvals

    async def hold():
        await asyncio.Future()

    tasks = [asyncio.create_task(hold()) for _ in range(4)]
    for kind, task in zip(("listen", "mic", "camera"), tasks):
        host.streams.active[kind] = 1, task
        host.streams.owners[kind] = "abcdef"
        host.streams.ready.add(kind)
    host.mirror.extended = True
    host.mirror.owner, host.mirror.task, host.mirror.control = "abcdef", tasks[-1], False
    ui.update()
    window.update()
    assert any("text" in w.keys() and w.cget("text") == "Second monitor" for w in children(ui.live))
    stops = [w for w in children(ui.live) if isinstance(w, ttk.Button)]
    assert len(stops) == 4 and all(w.winfo_ismapped() for w in stops)
    assert ui.devices.winfo_height() >= 42
    for i, stop in enumerate(stops):
        stop.invoke()
        assert tasks[i].cancelling() and not any(t.cancelling() for t in tasks[i+1:])
    await asyncio.gather(*tasks, return_exceptions=True)
    host.streams.active.clear()
    host.streams.owners.clear()
    host.streams.ready.clear()
    host.mirror.extended = False
    host.mirror.owner = host.mirror.task = None
    ui.update()
    ui.access_tab.invoke()
    window.update()
    assert not ui.live.winfo_children()
    host.mirror.window_error = "Test failure\nDirect: integer overflow"
    ui.update()
    next(w for w in children(ui.live) if w.cget("text") == "Live Window details").invoke()
    window.update()
    assert ui.report.winfo_ismapped()
    report_buttons = {w.cget("text"): w for w in children(ui.report) if isinstance(w, ttk.Button)}
    report_buttons["Copy details"].invoke()
    assert window.clipboard_get() == host.mirror.window_error
    report_buttons["Close"].invoke()
    assert ui.report is None
    host.mirror.window_error = None
    ui.update()
    assert not ui.live.winfo_children()
    for switch in ui.switches:
        switch.event_generate("<Button-1>", x=5, y=5)
    assert all("abcdef" in group for group in (host.apps, host.sharing, host.network, host.agents, host.power))
    ui.companion()
    panel = next(w for w in children(window) if isinstance(w, tk.Toplevel) and "Companion" in w.title())
    with patch("orbix.filedialog.askdirectory", return_value=str(Path.cwd())), \
            patch("orbix.messagebox.askyesno", side_effect=[False, True]), \
            patch("companion.shutil.which", return_value="/usr/bin/false"):
        share = next(w for w in children(panel) if isinstance(w, ttk.Button) and "+ Codex" == w.cget("text"))
        share.invoke()
        assert not host.companion.sessions
        share.invoke()
        assert len(host.companion.sessions) == 1
        next(w for w in children(panel) if isinstance(w, ttk.Button) and w.cget("text") == "Revoke").invoke()
        assert not host.companion.sessions
    panel.destroy()
    ui.links()
    panel = next(w for w in children(window) if isinstance(w, tk.Toplevel) and "Continuity" in w.title())
    next(w for w in children(panel) if isinstance(w, ttk.Checkbutton) and "Allow" in w.cget("text")).invoke()
    assert "abcdef" in host.continuity.enabled
    next(w for w in children(panel) if isinstance(w, ttk.Entry)).insert(0, "https://example.org/")
    next(w for w in children(panel) if isinstance(w, ttk.Button) and "Save" in w.cget("text")).invoke()
    assert host.continuity.get("abcdef")["saved"] == ["https://example.org/"]
    panel.destroy()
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


async def hidden_start():
    window = tk.Tk()
    dashboards = []
    current = "127.0.0.1"

    def dashboard_factory(*args):
        dashboards.append(Dashboard(*args))
        return dashboards[-1]

    async def wait_for(predicate):
        async with asyncio.timeout(6):
            while not predicate():
                await asyncio.sleep(.05)

    with patch("orbix.tk.Tk", return_value=window), patch("orbix.Dashboard", side_effect=dashboard_factory), \
            patch("orbix.local_ip", side_effect=lambda: current):
        task = asyncio.create_task(main(None, 0, True))
        try:
            await wait_for(lambda: bool(dashboards))
            ui = dashboards[0]
            assert window.state() == "withdrawn"
            assert ui.ip == "127.0.0.1"
            current = "127.0.0.2"
            await wait_for(lambda: ui.ip == current)
            with socket.create_connection((current, ui.port), timeout=1):
                pass
            try:
                socket.create_connection(("127.0.0.1", ui.port), timeout=1).close()
                raise AssertionError("Old address still listening")
            except ConnectionRefusedError:
                pass
            approval = asyncio.create_task(ui.host.mirror.approve("Phone", current))
            await asyncio.sleep(.12)
            next(w for w in children(window) if isinstance(w, ttk.Button) and w.cget("text") == "Deny").invoke()
            assert await approval is None
            ui.host.mirror.dismiss()
            await main(None, 0)
            await wait_for(lambda: window.state() != "withdrawn")
            window.tk.call(window.protocol("WM_DELETE_WINDOW"))
            next(w for w in children(window) if isinstance(w, ttk.Button) and w.cget("text") == "Quit").invoke()
            await asyncio.wait_for(task, 5)
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)


asyncio.run(hidden_start())
print("Background launch, live IPv4 rebind, denial and restore passed")
