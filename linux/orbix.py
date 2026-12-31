import argparse
import asyncio
import io
import socket
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import qrcode
from PIL import Image, ImageDraw, ImageTk
from evdev.uinput import UInputError

from clipboard_sync import Preview
from controls import Controls
from server import Host, REQUESTS
from discovery import Discovery
from streams import TITLES
from webcam import cameras, create_camera, install_hint
import browse
import continuity
import session

BG, PANEL, TILE, LINE = "#0e121a", "#151b26", "#202a39", "#293342"
INK, MUTED, MINT, DIM = "#f4f7fc", "#a1aec2", "#74ebcc", "#143c39"
FONT = "Sans"


_pending = set()


def background(coro):
    task = asyncio.create_task(coro)
    _pending.add(task)
    task.add_done_callback(_pending.discard)


def local_ip():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        try:
            sock.connect(("192.0.2.1", 80))
        except OSError:
            return "127.0.0.1"
        return sock.getsockname()[0]


def logo():
    image = Image.new("RGBA", (192, 192))
    draw = ImageDraw.Draw(image)
    draw.ellipse((26, 26, 166, 166), outline=MINT, width=23)
    orbit = Image.new("RGBA", image.size)
    ImageDraw.Draw(orbit).ellipse((0, 58, 191, 134), outline=INK, width=9)
    image.alpha_composite(orbit.rotate(33, resample=Image.Resampling.BICUBIC))
    draw.ellipse((137, 27, 173, 63), fill=INK, outline=PANEL, width=5)
    return ImageTk.PhotoImage(image.resize((44, 44), Image.Resampling.LANCZOS))


def label(parent, text, size=10, color=INK, bold=False, **kwargs):
    return tk.Label(parent, text=text, bg=parent["bg"], fg=color, anchor="w", bd=0,
                    font=(FONT, size, "bold" if bold else "normal"), **kwargs)


def button(parent, text, command, style="TButton"):
    return ttk.Button(parent, text=text, command=command, style=style, cursor="hand2")


def theme(root):
    root.title("Orbix")
    root.configure(bg=BG)
    root.minsize(770, 604)
    root.geometry("880x670")
    root.mark = logo()
    root.iconphoto(True, root.mark)
    style = ttk.Style(root)
    style.theme_use("clam")
    for name, bg, fg, hover in [("TButton", TILE, INK, "#324157"),
                                 ("Mint.TButton", MINT, BG, "#a1f6de"),
                                 ("Quiet.TButton", PANEL, MUTED, TILE),
                                 ("Red.TButton", BG, "#ffacae", "#36212c")]:
        style.configure(name, font=(FONT, 10, "bold"), padding=(14, 10), borderwidth=0,
                        background=bg, foreground=fg, focuscolor=bg, relief="flat")
        style.map(name, background=[("active", hover)], foreground=[("disabled", "#6f7c90")])
    style.configure("TCombobox", padding=6, arrowcolor=MINT, background=TILE)
    style.map("TCombobox", fieldbackground=[("readonly", TILE)], foreground=[("readonly", INK)],
              selectbackground=[("readonly", TILE)], selectforeground=[("readonly", INK)])
    style.configure("TScrollbar", background=TILE, troughcolor=PANEL, borderwidth=0, arrowsize=12)


class Switch(tk.Canvas):
    def __init__(self, parent, command):
        super().__init__(parent, bg=parent["bg"], width=44, height=26, highlightthickness=0,
                         takefocus=True, cursor="hand2")
        self.bind("<Button-1>", lambda event: command())
        self.bind("<space>", lambda event: command())
        self.bind("<FocusIn>", lambda event: self.configure(highlightbackground=MINT, highlightthickness=1))
        self.bind("<FocusOut>", lambda event: self.configure(highlightthickness=0))
        self.state = None
        self.set(False)

    def set(self, on):
        if on == self.state:
            return
        self.state = on
        self.delete("all")
        color = MINT if on else "#3a4558"
        image = Image.new("RGBA", (176, 104))
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((4, 4, 172, 100), radius=48, fill=color)
        x = 124 if on else 52
        draw.ellipse((x-33, 19, x+33, 85), fill=BG if on else INK)
        self.photo = ImageTk.PhotoImage(image.resize((44, 26), Image.Resampling.LANCZOS))
        self.create_image(22, 13, image=self.photo)


class NotificationWindow:
    def __init__(self, parent, host, owner):
        self.host, self.owner = host, owner
        self.bridge = host.notifications
        self.win = win = tk.Toplevel(parent, bg=BG, padx=18, pady=16)
        win.title("Orbix · Notifications")
        win.geometry("510x240")
        label(win, host.devices[owner], 16, bold=True).pack(fill="x")
        row = tk.Frame(win, bg=BG)
        row.pack(fill="x", pady=8)
        label(row, "Send laptop alerts to this phone for this session").pack(side="left")
        self.switch = Switch(row, self.toggle)
        self.switch.pack(side="right")
        label(win, "Laptop alerts can contain sensitive text. Use the bell in Orbix on Android. The Plasma widget enables supported actions and replies.",
              10, MUTED, wraplength=490, justify="left").pack(fill="x")
        self.state = label(win, "", 10, MINT, wraplength=490, justify="left")
        self.state.pack(fill="x", pady=8)
        self.timer = None
        self.win.bind("<Destroy>", lambda event: self.win.after_cancel(self.timer)
                      if event.widget is self.win and self.timer else None)
        self.refresh()

    def toggle(self):
        if self.owner in self.host.devices:
            self.bridge.enable(self.owner, self.owner not in self.bridge.enabled)

    def refresh(self):
        if self.timer:
            self.win.after_cancel(self.timer)
            self.timer = None
        if self.owner not in self.host.devices:
            self.win.destroy()
            return
        enabled = self.owner in self.bridge.enabled
        self.switch.set(enabled)
        channel = self.bridge.sessions.get(self.owner)
        status = "Connected" if channel else "Start the bridge on your phone"
        widget = " · Reply widget online" if self.bridge.widget() else ""
        self.state.configure(text=(status + "\n" + self.bridge.source + widget) if enabled else "Off")
        self.timer = self.win.after(350, self.refresh)


class LinksWindow:
    def __init__(self, root, host, owner):
        self.host, self.owner, self.book = host, owner, host.continuity
        self.win = win = tk.Toplevel(root, bg=BG, padx=20, pady=18)
        win.title("Orbix · Continuity")
        label(win, host.devices[owner], 17, bold=True).pack(fill="x")
        self.access = tk.BooleanVar(value=owner in self.book.enabled)
        ttk.Checkbutton(win, text="Allow Continuity this session", variable=self.access,
                        command=self.toggle).pack(anchor="w", pady=8)
        label(win, "Apps access also allows opening links and reading browser tabs and media URLs.",
              10, MUTED, wraplength=490).pack(fill="x")
        self.entry = ttk.Entry(win, width=52)
        self.entry.pack(fill="x", pady=(14, 4))
        button(win, "Save link for phone", self.save).pack(fill="x")
        self.history = tk.BooleanVar()
        ttk.Checkbutton(win, text="Remember recent handoffs", variable=self.history,
                        command=lambda: self.change("history", self.history.get())).pack(anchor="w", pady=10)
        self.items = tk.Listbox(win, height=10, bg=PANEL, fg=INK, selectbackground=DIM,
                                selectforeground=MINT, bd=0, highlightthickness=0, exportselection=False)
        self.items.pack(fill="both", expand=True)
        row = tk.Frame(win, bg=BG)
        row.pack(fill="x", pady=10)
        button(row, "Open", self.open).pack(side="left")
        button(row, "Delete", self.remove).pack(side="left")
        button(row, "Clear recent", lambda: self.change("clear", None)).pack(side="right")
        self.status = label(win, "Paste a web link to add it to the shared reading list.", 10, MINT)
        self.status.pack(fill="x")
        self.rev = -1
        self.timer = None
        self.win.bind("<Destroy>", lambda event: self.win.after_cancel(self.timer)
                      if event.widget is self.win and self.timer else None)
        self.refresh()

    def toggle(self):
        if self.access.get() and self.owner in self.host.devices:
            self.book.enabled.add(self.owner)
        else:
            self.book.enabled.discard(self.owner)

    def change(self, op, value):
        if self.owner not in self.host.devices:
            return False
        try:
            self.book.change(self.owner, op, value)
            self.status.configure(text="Saved locally. Sync requires Continuity on both devices.")
            return True
        except (OSError, ValueError) as error:
            self.status.configure(text=str(error)[:65])
            return False

    def save(self):
        if self.change("save", self.entry.get().strip()):
            self.entry.delete(0, "end")

    def remove(self):
        if self.items.curselection():
            self.change("delete", self.urls[self.items.curselection()[0]])

    def open(self):
        if self.items.curselection():
            url = self.urls[self.items.curselection()[0]]
            if messagebox.askyesno("Open link?", url, parent=self.win):
                background(self.launch(url))

    async def launch(self, url):
        try:
            await asyncio.to_thread(browse.start, ["xdg-open", continuity.link(url)],
                                    lambda: self.owner in self.host.devices)
        except (ValueError, OSError):
            if self.win.winfo_exists():
                self.status.configure(text="Could not open link")

    def refresh(self):
        if self.timer:
            self.win.after_cancel(self.timer)
            self.timer = None
        if self.owner not in self.host.devices:
            self.win.destroy()
            return
        self.access.set(self.owner in self.book.enabled)
        if self.rev != self.book.revision:
            state = self.book.get(self.owner)
            self.rev = self.book.revision
            self.history.set(state["history"])
            self.urls = state["saved"] + state["recent"]
            self.items.delete(0, "end")
            for field in ("saved", "recent"):
                for url in state[field]:
                    self.items.insert("end", field.title() + "   " + url)
        self.timer = self.win.after(400, self.refresh)


class ClipboardWindow:
    def __init__(self, root, host, key):
        self.host, self.key = host, key
        self.offline = False
        self.view = Preview()
        host.previews[key] = self.view
        self.window = win = tk.Toplevel(root, bg=BG, padx=24, pady=22)
        win.title("Clipboard · Orbix")
        win.geometry("520x545")
        win.minsize(430, 460)
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", lambda event: self.close())
        label(win, "Phone clipboard", 18, bold=True).pack(fill="x")
        label(win, host.devices[key], color=MINT).pack(fill="x", pady=(3, 16))
        line = tk.Frame(win, bg=PANEL, padx=14, pady=10)
        line.pack(fill="x")
        label(line, "Sync clipboard", 11, bold=True).pack(side="left")
        self.sync = Switch(line, lambda: host.set_sync(key, key not in host.syncing))
        self.sync.pack(side="right")
        self.status = label(win, "Open Orbix on your phone to share a preview.", color=MUTED)
        self.status.pack(fill="x", pady=(14, 8))
        self.items = tk.Listbox(win, height=3, bg=PANEL, fg=INK, selectbackground=DIM,
                                selectforeground=MINT, font=(FONT, 10), borderwidth=0,
                                highlightthickness=0, exportselection=False, activestyle="none")
        self.items.pack(fill="x", pady=(0, 8))
        self.items.bind("<<ListboxSelect>>", lambda event: self.show())
        self.copy = button(win, "Copy to laptop", self.save, "Mint.TButton")
        self.copy.pack(side="bottom", fill="x", pady=(14, 0))
        self.copy.state(["disabled"])
        self.text = tk.Text(win, bg=PANEL, fg=INK, wrap="word", font=(FONT, 11), padx=14, pady=14,
                            highlightthickness=0, bd=0, state="disabled", height=5, width=28)
        self.text.pack(fill="both", expand=True)
        self.previous = None

    def close(self):
        self.host.previews.pop(self.key, None)
        self.view.items.clear()
        if self.window.winfo_exists():
            self.window.destroy()

    def selection(self):
        index = self.items.curselection()
        if index and index[0] < len(self.view.items):
            return self.view.items[index[0]]

    def show(self):
        item = self.selection()
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.photo = None
        if item:
            if item[0] == "text":
                self.text.insert("1.0", item[1].decode())
            else:
                with Image.open(io.BytesIO(item[1])) as image:
                    image.thumbnail((345, 180))
                    self.text.photo = ImageTk.PhotoImage(image)
                    self.text.image_create("1.0", image=self.text.photo)
        self.text.configure(state="disabled")
        self.copy.state(["!disabled" if item else "disabled"])

    def save(self):
        item = self.selection()
        if item:
            background(self.write(item))

    async def write(self, item):
        async with self.host.clipboard.lock:
            if self.host.previews.get(self.key) is not self.view:
                return
            try:
                await self.host.clipboard.put(*item[:2])
                status = "Copied to laptop"
            except (ValueError, OSError):
                status = "Could not write to the laptop clipboard."
            if self.window.winfo_exists():
                self.status.configure(text=status)

    def refresh(self):
        if not self.window.winfo_exists():
            return False
        if self.key not in self.host.sharing:
            self.close()
            return False
        if self.key not in self.host.sessions.values():
            if not self.offline:
                self.offline = True
                self.host.previews.pop(self.key, None)
                self.view.items.clear()
                self.items.delete(0, "end")
                self.show()
                self.status.configure(text="Open Orbix on your phone to reconnect.")
            return True
        if self.offline:
            self.offline = False
            self.view = Preview()
            self.previous = None
            self.host.previews[self.key] = self.view
            self.status.configure(text="Waiting for the phone clipboard…")
        self.sync.set(self.key in self.host.syncing)
        if self.previous != self.view.current:
            self.previous = self.view.current
            self.items.delete(0, "end")
            for i, (kind, data, key) in enumerate(self.view.items):
                title = "Image" if kind == "image" else " ".join(data.decode()[:80].split())
                tag = "Now" if key == self.view.current else "Earlier"
                self.items.insert("end", f"  {tag}    {title}")
            self.status.configure(text="Recent copies in this window" if self.previous else "Phone clipboard empty or private")
            if self.previous:
                self.items.selection_set(0)
            self.show()
        return True


class Dashboard:
    def __init__(self, root, host, address):
        self.root, self.host = root, host
        self.keys, self.rows = [], None
        self.displayed = None
        self.viewer = self.pair = self.close_box = None
        self.bind_ip = None
        self.port = 47832
        theme(root)
        sidebar = tk.Frame(root, bg=PANEL, width=268)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)
        brand = tk.Frame(sidebar, bg=PANEL)
        brand.pack(fill="x", padx=20, pady=(18, 18))
        label(brand, "", image=root.mark).pack(side="left")
        label(brand, "Orbix", 21, bold=True).pack(side="left", padx=10)
        self.mcp = button(brand, "MCP", self.mcp_access, "Quiet.TButton")
        self.mcp.pack(side="right")
        label(sidebar, "PAIRED PHONES", 9, MUTED, True).pack(fill="x", padx=24)
        foot = tk.Frame(sidebar, bg=PANEL)
        foot.pack(side="bottom", fill="x", padx=20, pady=14)
        label(foot, "Run on startup", 10, MUTED).pack(fill="x", pady=(0, 6))
        self.startup = ttk.Combobox(foot, values=("Off", "Background", "Launch app"), state="readonly")
        self.startup.pack(fill="x", pady=(0, 16))
        self.startup.set(session.startup_mode())
        self.startup.bind("<<ComboboxSelected>>", self.configure_startup)
        button(foot, "+  Pair a phone", self.invite, "Mint.TButton").pack(fill="x", pady=(0, 18))
        label(foot, "●   Listening", 10, MINT, True).pack(fill="x")
        self.address = label(foot, address, 10, MUTED)
        self.address.pack(fill="x", pady=(4, 0))
        self.live = tk.Frame(sidebar, bg=PANEL)
        self.live.pack(side="bottom", fill="x", padx=14)
        self.current_sessions = None
        self.report = self.last_error = None
        style = ttk.Style(root)
        style.configure("Stop.TButton", font=(FONT, 9, "bold"), padding=(6, 5),
                        background=TILE, foreground="#ffacae", width=5)
        style.configure("Phone.Treeview", rowheight=42, font=(FONT, 11), borderwidth=0,
                        background=PANEL, fieldbackground=PANEL, foreground=INK)
        style.map("Phone.Treeview", background=[("selected", DIM)], foreground=[("selected", MINT)])
        style.layout("Phone.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        self.devices = ttk.Treeview(sidebar, style="Phone.Treeview", columns=("name",),
                                    show="", selectmode="browse", cursor="hand2")
        self.devices.column("name", width=160, stretch=True)
        self.devices.pack(fill="both", expand=True, padx=18, pady=8)
        self.devices.bind("<<TreeviewSelect>>", lambda event: self.update())
        self.main = main = tk.Frame(root, bg=BG)
        root.bind("<Escape>", lambda event: self.dismiss() if self.pair else None, add="+")
        main.pack(fill="both", expand=True, padx=32, pady=28)
        self.empty = tk.Frame(main, bg=BG)
        label(self.empty, "", image=root.mark).pack()
        label(self.empty, "Connect your phone", 19, bold=True).pack(pady=(14, 8))
        label(self.empty, "Pair over Wi-Fi to control this laptop.", 11, MUTED).pack()
        button(self.empty, "Show pairing code", self.invite).pack(pady=22)
        self.detail = detail = tk.Frame(main, bg=BG)
        self.connection = label(detail, "", 9, MINT, True)
        self.connection.pack(fill="x")
        self.name = label(detail, "", 21, bold=True)
        self.name.pack(fill="x", pady=(4, 12))
        tabs = tk.Frame(detail, bg=BG)
        tabs.pack(fill="x", pady=(0, 10))
        self.access_tab = button(tabs, "Device access", lambda: self.show_policy(False))
        self.access_tab.pack(side="left")
        self.policy_tab = button(tabs, "Approvals", lambda: self.show_policy(True))
        self.policy_tab.pack(side="left", padx=6)
        button(tabs, "Notifications", self.alerts).pack(side="left")
        self.access = tk.Frame(detail, bg=BG)
        self.policy = tk.Frame(detail, bg=BG)
        self.rules = {}
        for key, title in [
                ("all", "Auto-approve reconnect and streams"),
                ("computer", "Computer · Share screen and allow input"),
                ("refresh", "Reconnect this phone"),
                ("listen", "Laptop audio"),
                ("mic", "Phone microphone"),
                ("camera", "Phone webcam"),
                ("window", "Live Window · View only"),
                ("mirror", "Mirror and second monitor"),
                ("restore", "Remember Wayland sharing permission"),
                ("control", "Allow mirror and display input")]:
            row = tk.Frame(self.policy, bg=PANEL, padx=14, pady=2)
            row.pack(fill="x", pady=(0, 3))
            switch = Switch(row, lambda k=key: self.change_rule(k))
            switch.pack(side="right")
            self.rules[key] = switch
            label(row, title, 10, MINT if key == "all" else INK, True).pack(side="left")
        self.hint = label(self.policy, "", 9, MUTED, justify="left", wraplength=420)
        self.hint.pack(fill="x", pady=6)
        self.show_policy(False)
        self.switches = []
        for title, note, group, setter in [
                ("Apps & keyboard", "Launch apps, switch windows and tabs, type remotely", host.apps, host.set_apps),
                ("Clipboard", "Share text and images between devices", host.sharing, host.set_sharing),
                ("Connections", "Change Wi-Fi and connect paired Bluetooth devices", host.network, host.set_network),
                ("Agent", "Run tasks while Orbix is open, even if the phone disconnects", host.agents, host.set_agent),
                ("Power controls", "Lock, suspend, restart or shut down this laptop", None, host.set_power)]:
            line = tk.Frame(self.access, bg=PANEL, padx=16, pady=6)
            line.pack(fill="x", pady=(0, 3))
            switch = Switch(line, lambda g=group, f=setter: self.toggle(g, f))
            switch.pack(side="right", padx=(10, 0))
            self.switches.append(switch)
            label(line, title, 11, INK, True).pack(fill="x")
            label(line, note, 9, MUTED).pack(fill="x", pady=(4, 0))
        label(self.access, "Power and approval settings survive restarts.", 9, MUTED).pack(fill="x", pady=7)
        actions = tk.Frame(self.access, bg=BG)
        actions.pack(fill="x", pady=6)
        self.open_clip = button(actions, "Open clipboard", self.clipboard)
        self.open_clip.pack(side="left")
        button(actions, "Continuity", self.links).pack(side="left", padx=5)
        button(actions, "Companion", self.companion).pack(side="left")
        button(actions, "Unpair", self.revoke, "Red.TButton").pack(side="right")
        self.update()

    def companion(self):
        key = self.selected()
        hub = self.host.companion
        if key not in self.host.agents:
            messagebox.showinfo("Agent Companion", "Enable Agent for this phone first.")
            return
        win = tk.Toplevel(self.root, bg=PANEL, padx=20, pady=20)
        win.title("Agent Companion · Orbix")
        label(win, self.host.devices[key], 16, MINT, True).pack(anchor="w")
        label(win, "Choose a trusted project. This phone can send prompts, see code and "
              "tool output, and approve commands. The CLI uses your local account and "
              "its own permissions. Closing this panel keeps sessions active.",
              wraplength=430, justify="left").pack(pady=12)
        rows = tk.Frame(win, bg=PANEL)
        rows.pack(fill="x")
        controls = tk.Frame(win, bg=PANEL)
        controls.pack(fill="x", pady=8)

        def share(engine):
            folder = filedialog.askdirectory(parent=win, mustexist=True)
            if not folder or key not in self.host.agents:
                return
            if not messagebox.askyesno("Share with phone?",
                    f"Allow {self.host.devices[key]} to direct {engine} in {folder}?\n"
                    "This can modify files or run commands and incur API charges.", parent=win):
                return
            try:
                hub.share(key, engine, folder)
            except (OSError, ValueError) as error:
                messagebox.showerror("Cannot share", str(error), parent=win)
            refresh()

        def revoke(uid):
            if uid in hub.sessions:
                hub.remove(uid)
            refresh()

        def refresh():
            for child in rows.winfo_children():
                child.destroy()
            for item in hub.sessions.values():
                if item.owner == key:
                    row = tk.Frame(rows, bg=PANEL)
                    row.pack(fill="x", pady=4)
                    button(row, "Revoke", lambda uid=item.id: revoke(uid), "Red.TButton").pack(side="right")
                    label(row, f"{item.engine} · {item.folder.name[:24]} · {item.state}", 10).pack(side="left")

        for engine in ("Codex", "Claude Code"):
            button(controls, "+ " + engine, lambda name=engine: share(name)).pack(side="left", padx=4)
        button(controls, "Refresh", refresh).pack(side="right")
        refresh()

    def mcp_access(self):
        bridge = self.host.skill
        if bridge.owner:
            bridge.stop()
            self.mcp.configure(text="MCP")
            return
        key = self.selected()
        if key not in self.host.agents:
            messagebox.showinfo("Orbix MCP", "Select a paired phone and enable Agent first.")
            return
        if bridge.starting:
            return
        dialog = tk.Toplevel(self.root, bg=PANEL, padx=20, pady=16)
        dialog.title("Local agent access")
        label(dialog, "Local MCP access", 15, bold=True).pack(anchor="w")
        label(dialog, self.host.devices[key] + " · " + key[:8], color=MINT).pack(anchor="w", pady=8)
        label(dialog, "Local programs running as you can inspect desktop readings, routine names "
              "and permitted app or connection status. An agent may send results to its provider. "
              "Review mode also allows individual requests for actions and screenshots. "
              "Stop MCP here to end access and cancel unfinished MCP work.",
              wraplength=400, justify="left").pack(pady=8)

        async def activate(write):
            try:
                await bridge.start(key, write, self.review_mcp)
                self.mcp.configure(text="Stop MCP")
            except (ValueError, OSError) as exc:
                messagebox.showerror("MCP unavailable", str(exc))

        def choose(write):
            dialog.destroy()
            background(activate(write))

        button(dialog, "Cancel", dialog.destroy).pack(side="left")
        button(dialog, "Read only", lambda: choose(False), "Mint.TButton").pack(side="left", padx=5)
        button(dialog, "Review requests", lambda: choose(True)).pack(side="right")
        dialog.grab_set()

    async def review_mcp(self, owner, preview):
        import json
        future = asyncio.get_running_loop().create_future()
        dialog = tk.Toplevel(self.root, bg=PANEL, padx=16, pady=14)
        dialog.title("Orbix · Local agent request")
        label(dialog, self.host.devices[owner] + " · " + owner[:8], color=MINT).pack(anchor="w")
        title = ("Share one screen image with the agent and its provider?"
                 if preview.get("screenshot") else "Allow this exact request once?")
        label(dialog, title, 12, bold=True).pack(pady=10)
        if preview.get("private_page"):
            label(dialog, "Share one PRIVATE tab screenshot with the agent and provider?", color=MINT).pack()
        if not preview.get("screenshot"):
            area = tk.Frame(dialog, bg=PANEL)
            area.pack(fill="both", expand=True, pady=8)
            body = tk.Text(area, width=60, height=14, wrap="char", bg=TILE, fg=INK, padx=8, pady=8)
            scroll = ttk.Scrollbar(area, command=body.yview)
            scroll.pack(side="right", fill="y")
            body.configure(yscrollcommand=scroll.set)
            body.pack(side="left", fill="both", expand=True)
            if "steps" in preview:
                for i, row in enumerate(preview["steps"], 1):
                    condition = "" if row["when"] == "always" else f' if {row["when"]} {row["match"]}'
                    body.insert("end", f'{i}. {row["action"]}  {row["value"]}{condition}\n')
                if preview["delay"]:
                    body.insert("end", f'\nDelay in seconds: {preview["delay"]}')
                if preview["trigger"]:
                    body.insert("end", f'\nTrigger: {preview["trigger"]}')
                if preview["private_session"]:
                    body.insert("end", "\nReuse private session " + preview["private_session"][:8])
            else:
                body.insert("1.0", json.dumps(preview, ensure_ascii=False, indent=2))
            body.configure(state="disabled")

        def resolve(choice):
            if not future.done():
                future.set_result(choice)

        button(dialog, "Deny", lambda: resolve(False)).pack(side="left")
        button(dialog, "Allow once", lambda: resolve(True), "Mint.TButton").pack(side="right")
        dialog.protocol("WM_DELETE_WINDOW", lambda: resolve(False))
        dialog.bind("<Escape>", lambda _: resolve(False))
        dialog.lift()
        try:
            return await future
        finally:
            if dialog.winfo_exists():
                dialog.destroy()

    def show_policy(self, enabled):
        self.access_tab.configure(style="TButton" if enabled else "Mint.TButton")
        self.policy_tab.configure(style="Mint.TButton" if enabled else "TButton")
        (self.access if enabled else self.policy).pack_forget()
        (self.policy if enabled else self.access).pack(fill="x")

    def change_rule(self, kind):
        key = self.selected()
        if not key:
            return
        grants = self.host.approvals.get(key, frozenset())
        if kind == "all":
            updated = grants - REQUESTS if REQUESTS <= grants else grants | REQUESTS
        elif kind in ("control", "restore") and "mirror" not in grants:
            return
        else:
            updated = grants ^ {kind}
        try:
            self.host.set_approvals(key, updated)
        except OSError:
            messagebox.showerror("Approvals", "Could not save permissions. No changes made.", parent=self.root)
        self.update()

    def window_details(self):
        report = self.host.mirror.window_error
        if not report:
            return
        if self.report:
            self.report.destroy()
        self.report = panel = tk.Frame(self.main, bg=BG)
        panel.place(relwidth=1, relheight=1)
        header = tk.Frame(panel, bg=BG)
        header.pack(fill="x", pady=(0, 18))
        button(header, "Close", self.hide_report, "Quiet.TButton").pack(side="right")
        label(header, "Live Window", 18, bold=True).pack(side="left")
        label(panel, "Last capture error", 11, MINT, True).pack(fill="x", pady=(0, 8))
        label(panel, "Review local paths before sharing. Copying may sync your clipboard.",
              10, MUTED, wraplength=380, justify="left").pack(fill="x", pady=(0, 12))

        def copy():
            try:
                self.root.clipboard_clear()
                self.root.clipboard_append(report)
                copy_button.configure(text="Copied")
            except tk.TclError:
                copy_button.configure(text="Copy failed")

        copy_button = button(panel, "Copy details", copy, "Mint.TButton")
        copy_button.pack(side="bottom", anchor="e", pady=12)
        view = tk.Text(panel, wrap="word", bg=PANEL, fg=INK, padx=14, pady=14, bd=0,
                       highlightthickness=0, font=(FONT, 10), exportselection=False)
        scroll = ttk.Scrollbar(panel, command=view.yview)
        scroll.pack(side="right", fill="y")
        view.configure(yscrollcommand=scroll.set)
        view.pack(fill="both", expand=True)
        view.insert("1.0", report)
        view.configure(state="disabled")

    def hide_report(self):
        if self.report:
            self.report.destroy()
            self.report = None

    def show_sessions(self):
        host = self.host
        sessions = []
        for kind, key in host.streams.owners.items():
            task = host.streams.active[kind][1]
            sessions.append((kind, key, task, "Live" if kind in host.streams.ready else "Starting"))
        mirror = host.mirror
        if mirror.owner:
            mode = "Starting" if mirror.control is None else "Control" if mirror.control else "View only"
            if mirror.computer:
                mode = "Computer"
            sessions.append(("mirror", mirror.owner, mirror.task, mode))
        if sessions == self.current_sessions and mirror.window_error == self.last_error:
            return
        self.current_sessions = sessions
        if self.last_error != mirror.window_error:
            self.hide_report()
            self.last_error = mirror.window_error
        for widget in self.live.winfo_children():
            widget.destroy()
        if self.last_error:
            button(self.live, "Live Window details", self.window_details).pack(fill="x", pady=4)
        for kind, key, task, mode in sessions:
            row = tk.Frame(self.live, bg=PANEL)
            row.pack(fill="x", pady=3)
            def stop(k=kind, t=task):
                self.stop_session(k, t)

            button(row, "Stop", stop, "Stop.TButton").pack(side="right")
            display = "Second monitor" if mirror.extended else "Screen mirror"
            if mirror.window:
                display = "Live Window"
            label(row, TITLES.get(kind, display), 9, MINT, True).pack(fill="x")
            label(row, f"{host.devices.get(key, '')[:14]} · {mode}", 9, MUTED).pack(fill="x")

    def stop_session(self, kind, task):
        if kind == "mirror":
            if self.host.mirror.task is task:
                self.host.mirror.stop()
        elif kind in self.host.streams.active and self.host.streams.active[kind][1] is task:
            self.host.streams.stop(kind=kind)

    def configure_startup(self, event=None):
        try:
            session.set_startup(self.startup.get(), self.bind_ip, self.port)
        except (OSError, ValueError) as error:
            self.startup.set(session.startup_mode())
            messagebox.showerror("Startup", str(error), parent=self.root)

    def ask_close(self, quit_app):
        if self.close_box:
            self.close_box.lift()
            return
        dialog = self.close_box = tk.Toplevel(self.root, bg=PANEL, padx=24, pady=22)
        dialog.title("Close Orbix")
        dialog.transient(self.root)
        dialog.resizable(False, False)
        label(dialog, "Keep Orbix running?", 17, bold=True).pack(fill="x")
        keep = tk.BooleanVar(dialog, True)
        tk.Checkbutton(dialog, text="Keep running in the background", variable=keep, bg=PANEL,
                       fg=INK, activebackground=PANEL, activeforeground=INK, selectcolor=BG,
                       font=(FONT, 11)).pack(anchor="w", pady=(16, 6))
        label(dialog, "Paired phones can stay connected. Open Orbix again\nto restore the window. Quit stops all tasks.", color=MUTED).pack()
        row = tk.Frame(dialog, bg=PANEL)
        row.pack(fill="x", pady=(20, 0))

        def cancel():
            dialog.destroy()
            self.close_box = None

        def finish():
            hide = keep.get()
            cancel()
            if not hide:
                quit_app()
                return
            self.dismiss()
            if self.viewer:
                self.viewer.close()
                self.viewer = None
            self.root.withdraw()

        button(row, "Cancel", cancel).pack(side="left")
        button(row, "Quit", lambda: (cancel(), quit_app()), "Red.TButton").pack(side="left", padx=8)
        apply = button(row, "Background", finish, "Mint.TButton")
        apply.pack(side="right")
        keep.trace_add("write", lambda *_: apply.configure(state="normal" if keep.get() else "disabled"))
        dialog.protocol("WM_DELETE_WINDOW", cancel)
        dialog.bind("<Escape>", lambda event: cancel())
        dialog.grab_set()

    def selected(self):
        selection = self.devices.selection()
        return selection[0] if selection else None

    def toggle(self, group, setter):
        key = self.selected()
        if key:
            setter(key, key not in (self.host.power if group is None else group))
            self.update()

    def revoke(self):
        key = self.selected()
        if key and messagebox.askyesno("Unpair phone", "Disconnect this phone and remove its access?", parent=self.root):
            self.host.revoke(key)
            self.update()

    def alerts(self):
        key = self.selected()
        if key in self.host.devices:
            NotificationWindow(self.root, self.host, key)

    def links(self):
        key = self.selected()
        if key in self.host.devices:
            LinksWindow(self.root, self.host, key)

    def clipboard(self):
        key = self.selected()
        if key in self.host.sharing and key in self.host.sessions.values():
            if self.viewer:
                self.viewer.close()
            self.viewer = ClipboardWindow(self.root, self.host, key)

    def invite(self):
        self.hide_report()
        if self.pair:
            self.pair.lift()
            return
        self.pair = tk.Frame(self.main, bg=PANEL)
        self.pair.place(relwidth=1, relheight=1)
        win = tk.Frame(self.pair, bg=PANEL)
        win.place(relx=.5, rely=.5, anchor="center")
        label(win, "Pair a phone", 18, bold=True).pack()
        label(win, "On the same Wi-Fi, open Orbix and tap Scan QR.", color=MUTED).pack(pady=12)
        code = qrcode.QRCode(box_size=5)
        code.add_data(self.host.invite(self.ip, self.port))
        self.qr = label(win, "")
        self.qr.image = ImageTk.PhotoImage(code.make_image().get_image())
        self.qr.configure(image=self.qr.image)
        self.qr.pack(pady=5)
        self.timer = label(win, "", color=MINT)
        self.timer.pack(pady=10)
        button(win, "Cancel", self.dismiss).pack()

    def dismiss(self):
        self.host.ticket = None
        if self.pair:
            self.pair.destroy()
            self.pair = self.qr = None

    def update(self):
        host = self.host
        self.show_sessions()
        if not host.skill.owner and self.mcp["text"] != "MCP":
            self.mcp.configure(text="MCP")
        rows = [(key, name, key in host.sessions.values()) for key, name in host.devices.items()]
        if self.rows != rows:
            selected = self.selected()
            self.rows = rows
            self.keys = [row[0] for row in rows]
            self.devices.delete(*self.devices.get_children())
            for key, name, online in rows:
                self.devices.insert("", "end", iid=key, values=(f"  {'●' if online else '○'}   {name[:17]}",))
            if rows:
                self.devices.selection_set(selected if selected in self.keys else self.keys[0])
        key = self.selected()
        grants = host.approvals.get(key, frozenset())
        state = (key, grants, host.devices.get(key), key in host.sessions.values(), key in host.apps,
                 key in host.sharing, key in host.network, key in host.agents, key in host.power)
        if self.displayed != state:
            self.displayed = state
            if not key:
                self.detail.pack_forget()
                self.empty.place(relx=.5, rely=.5, anchor="center")
            else:
                self.empty.place_forget()
                self.detail.pack(fill="both", expand=True)
                online = key in host.sessions.values()
                self.name.configure(text=host.devices[key])
                for kind, switch in self.rules.items():
                    switch.set(REQUESTS <= grants if kind == "all" else kind in grants)
                for kind in ("restore", "control"):
                    row = self.rules[kind].master
                    if "mirror" in grants:
                        row.pack(fill="x", pady=(0, 3), before=self.hint)
                    else:
                        row.pack_forget()
                self.hint.configure(text="Computer shares screen images with the provider and allows input. "
                                    + ("Wayland may still ask the first time or after access expires."
                                       if "mirror" in grants else "Choose view or control when sharing your screen."))
                self.connection.configure(text=("CONNECTED" if online else "OFFLINE") + "   /   " + key[:6].upper(),
                                          fg=MINT if online else MUTED)
                for switch, group in zip(self.switches, (host.apps, host.sharing, host.network, host.agents, host.power)):
                    switch.set(key in group)
                self.open_clip.state(["!disabled" if online and key in host.sharing else "disabled"])
        if self.pair:
            if not host.ticket or time.monotonic() >= host.expires:
                self.dismiss()
            else:
                self.timer.configure(text=f"Expires in {int(host.expires - time.monotonic()) + 1}s")
        if self.viewer and not self.viewer.refresh():
            self.viewer = None


async def main(ip, port, background=False):
    config = Path.home() / ".config"
    legacy = config / "deskpilot"
    folder = legacy if (legacy / "identity.pem").exists() else config / "orbix"
    instance = session.Session(folder)
    if not instance.acquire(background):
        return
    try:
        await run_desktop(ip, port, background, folder, instance)
    finally:
        instance.close()


async def run_desktop(ip, port, background, folder, instance):
    root = tk.Tk()
    if background:
        root.withdraw()
    running = True

    def stop():
        nonlocal running
        running = False

    root.protocol("WM_DELETE_WINDOW", lambda: ui.ask_close(stop))

    async def approve(name, address, refresh=False):
        dialog = tk.Toplevel(root, bg=PANEL, padx=24, pady=20)
        dialog.title("Reconnect · Orbix" if refresh else "Pair device")
        answer = asyncio.get_running_loop().create_future()

        def resolve(choice):
            if not answer.done():
                answer.set_result(choice)

        label(dialog, "Reconnect this phone?" if refresh else "Pair this phone?", 17, bold=True).pack(fill="x")
        label(dialog, f"{name}  ·  {address}", 11, MINT).pack(fill="x", pady=(10, 6))
        label(dialog, "Allow this device to control the laptop?", color=MUTED).pack(pady=(0, 20))
        button(dialog, "Deny", lambda: resolve(False)).pack(side="left")
        button(dialog, "Allow", lambda: resolve(True), "Mint.TButton").pack(side="right")
        dialog.protocol("WM_DELETE_WINDOW", lambda: resolve(False))
        dialog.lift()
        dialog.attributes("-topmost", True)
        dialog.grab_set()
        try:
            return await asyncio.wait_for(answer, 45)
        except TimeoutError:
            return False
        finally:
            if running:
                dialog.destroy()

    host = Host(folder, Controls(), approve,
                lambda name, address: approve(name, address, True))
    host.routines.worker = asyncio.create_task(host.routines.watch())
    try:
        await asyncio.to_thread(host.controls.open_mouse)
    except (ImportError, OSError):
        pass
    try:
        await asyncio.to_thread(host.media.keys.open)
    except (OSError, UInputError):
        pass
    async def listen(address):
        return await asyncio.start_server(host.handle, address, port, ssl=host.context,
                                          ssl_handshake_timeout=6, limit=8192)

    address = ip or local_ip()
    server = await listen(address)
    port = server.sockets[0].getsockname()[1]
    discovery = Discovery(lambda: host.devices)
    discovery.endpoint = (address, port)
    try:
        await discovery.start_server()
    except OSError as error:
        print(f"Automatic discovery unavailable: {error}")
    ui = Dashboard(root, host, f"{address} · {port}")
    ui.ip, ui.port = address, port
    ui.bind_ip = ip
    sharing = None

    def dismiss_share():
        nonlocal sharing
        if sharing and running:
            sharing.destroy()
        sharing = None

    async def ask_share(name, address, computer=False):
        nonlocal sharing
        sharing = box = tk.Toplevel(root, bg=PANEL, padx=16, pady=12)
        extended = computer in ("extend", "extend_touch")
        box.title("Second monitor · Orbix" if extended else "Mirror · Orbix")
        box.attributes("-topmost", True)
        box.resizable(False, False)
        answer = asyncio.get_running_loop().create_future()
        question = "Create a second monitor?" if extended else "Allow computer use?" if computer else "Share your screen?"
        if computer == "window":
            box.title("Live Window · Orbix")
            question = "Share one window?"
        title = label(box, question, 15, bold=True)
        title.pack(fill="x")
        label(box, f"{name}  ·  {address}", 10, MINT).pack(fill="x", pady=6)
        controls = tk.BooleanVar(box, False)
        options = tk.Frame(box, bg=PANEL)
        options.pack(fill="x")
        remember = tk.BooleanVar(box, False)
        if computer == "window":
            label(box, "View only. Choose a window or tab on this laptop.", 10, INK).pack(pady=8)
            controls.set(True)
        elif extended:
            label(box, "Drag windows onto the new display. Close the viewer to remove it.", 10, INK).pack(pady=8)
            if computer == "extend_touch":
                label(box, "Allow touch gestures or shared mouse control on this display.", 10, INK).pack(pady=4)
        elif computer == "tab":
            label(box, "Share this chat's private browser page with the phone's model provider?\nIt can click, scroll and type in that page. Stop from the Mirror panel.", 10, INK).pack(pady=8)
            controls.set(True)
        elif computer:
            label(box, "The phone will send screenshots and visible control labels\nto its model provider. It can click, type and use shortcuts.\nClose sensitive content first. Stop from the Mirror panel.", 10, INK).pack(pady=8)
            controls.set(True)
        else:
            tk.Checkbutton(options, text="Allow clicks, scrolling, window titles and switching tabs or windows",
                       variable=controls, bg=PANEL, fg=INK, activebackground=PANEL,
                       activeforeground=INK, selectcolor=BG).pack(pady=8)

        def decide(mode):
            if not answer.done():
                answer.set_result(mode)

        if computer and not extended:
            prompt = ("Always allow Live Window for this phone" if computer == "window"
                      else "Always allow this phone for desktop and private page control")
            tk.Checkbutton(box, text=prompt,
                           variable=remember, bg=PANEL, fg=INK, activebackground=PANEL,
                           activeforeground=INK, selectcolor=BG).pack(before=options, pady=6)
        button(options, "Deny", lambda: decide(None)).pack(side="left")
        if computer == "extend_touch":
            button(options, "Allow touch", lambda: decide(True), "Mint.TButton").pack(side="right")
            button(options, "View only", lambda: decide(False)).pack(side="right")
        else:
            button(options, "Allow" if computer else "Share",
                   lambda: decide("remember" if computer and remember.get() else controls.get()),
                   "Mint.TButton").pack(side="right")
        box.protocol("WM_DELETE_WINDOW", lambda: decide(None))
        try:
            return await answer
        finally:
            dismiss_share()

    streams = {}

    def dismiss_stream(kind):
        box = streams.pop(kind, None)
        if box and running:
            box.destroy()

    async def ask_stream(kind, name, ip, display=False):
        box = streams[kind] = tk.Toplevel(root, bg=PANEL, padx=16, pady=12)
        box.title(TITLES[kind] + " · Orbix")
        box.attributes("-topmost", True)
        box.geometry(f"+20+{50 + list(TITLES).index(kind) * 175}")
        title = label(box, TITLES[kind], 15, bold=True)
        title.pack(fill="x")
        label(box, f"{name}  ·  {ip}", 10, MINT).pack(fill="x", pady=6)
        if display:
            label(box, "Send playback from second monitor apps to the phone.", 9, MUTED).pack(fill="x")
        elif kind == "listen":
            label(box, "Playback can continue in the background on the phone.", 9, MUTED).pack(fill="x")
        answer = asyncio.get_running_loop().create_future()

        def decide(value):
            if not answer.done():
                answer.set_result(value)

        setup = None
        options = tk.Frame(box, bg=PANEL)
        options.pack(fill="x")
        row = tk.Frame(box, bg=PANEL)
        row.pack(fill="x")
        button(row, "Deny", lambda: decide(False)).pack(side="left")
        allow = button(row, "Allow", lambda: decide(True), "Mint.TButton")
        allow.pack(side="right")
        if kind == "camera":
            selector = ttk.Combobox(options, state="readonly", width=38)
            selector.pack(fill="x")
            note = label(options, "", 10, MUTED, wraplength=370, justify="left")
            note.pack(fill="x", pady=6)
            paths = []

            def refresh():
                choices = cameras()
                paths[:] = sorted(choices, key=lambda path: choices[path].casefold() != "orbix")
                selector.configure(values=[f"{choices[path]}  ·  {path}" for path in paths])
                selector.set("")
                if paths:
                    selector.current(0)
                allow.configure(state="normal" if paths else "disabled")
                note.configure(text="Choose the output to use for this session." if paths else
                               "No writable loopback camera. Install v4l2loopback-dkms and matching kernel headers, then choose Create.")

            async def create():
                try:
                    await create_camera()
                    refresh()
                except (OSError, RuntimeError, TimeoutError) as exc:
                    note.configure(text=str(exc) or "Setup timed out")
                finally:
                    if box.winfo_exists():
                        create_button.configure(state="normal")

            def request_setup():
                nonlocal setup
                create_button.configure(state="disabled")
                note.configure(text="Approve Linux authentication to create the virtual camera.")
                setup = asyncio.create_task(create())

            def help_camera():
                messagebox.showinfo("Virtual camera setup", install_hint(), parent=box)

            create_button = button(options, "Create camera", request_setup)
            create_button.pack(side="left", pady=8)
            button(options, "Setup help", help_camera).pack(side="left", padx=6)
            button(options, "Refresh", refresh).pack(side="right", pady=8)
            allow.configure(command=lambda: decide(paths[selector.current()]) if paths else None)
            refresh()
        box.protocol("WM_DELETE_WINDOW", lambda: decide(False))
        try:
            return await answer
        finally:
            if setup and not setup.done():
                setup.cancel()
                await asyncio.gather(setup, return_exceptions=True)
            dismiss_stream(kind)

    host.streams.approve = ask_stream
    host.streams.dismiss = dismiss_stream
    host.mirror.approve = ask_share
    host.mirror.dismiss = dismiss_share
    check = restore = 0
    try:
        while running:
            if time.monotonic() >= restore:
                restore = time.monotonic() + .25
                if instance.show_requested():
                    root.deiconify()
                    root.lift()
                    root.focus_force()
            if not ip and time.monotonic() >= check:
                check = time.monotonic() + 3
                current = local_ip()
                if current != ui.ip:
                    try:
                        replacement = await listen(current)
                    except OSError:
                        pass
                    else:
                        server.close()
                        server = replacement
                        if ui.pair:
                            ui.dismiss()
                        ui.ip = current
                        discovery.endpoint = (current, port)
                        for client in list(host.clients):
                            if (client.get_extra_info("sockname") or (None,))[0] != current:
                                client.close()
                        ui.address.configure(text=f"{current} · {port}")
            ui.update()
            root.update()
            await asyncio.sleep(0.04)
    finally:
        discovery.close()
        server.close()
        streams_running = [task for _, task in host.streams.active.values()]
        streams_running.extend(host.companion.jobs)
        task = host.mirror.task
        host.close()
        if task:
            await asyncio.gather(task, return_exceptions=True)
        await asyncio.gather(*streams_running, return_exceptions=True)
        await server.wait_closed()
    root.destroy()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--ip")
    parser.add_argument("--port", type=int, default=47832)
    parser.add_argument("--background", action="store_true")
    args = parser.parse_args()
    asyncio.run(main(args.ip, args.port, args.background))
