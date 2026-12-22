import argparse
import asyncio
import io
import socket
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

import qrcode
from PIL import Image, ImageDraw, ImageTk
from evdev.uinput import UInputError

from clipboard_sync import Preview
from controls import Controls
from server import Host

BG, PANEL, TILE, LINE = "#0e121a", "#151b26", "#202a39", "#293342"
INK, MUTED, MINT, DIM = "#f4f7fc", "#a1aec2", "#74ebcc", "#143c39"
FONT = "Sans"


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
            asyncio.create_task(self.write(item))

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
        self.viewer = self.pair = None
        theme(root)
        sidebar = tk.Frame(root, bg=PANEL, width=268)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)
        brand = tk.Frame(sidebar, bg=PANEL)
        brand.pack(fill="x", padx=20, pady=(24, 32))
        label(brand, "", image=root.mark).pack(side="left")
        label(brand, "Orbix", 21, bold=True).pack(side="left", padx=10)
        label(sidebar, "PAIRED PHONES", 9, MUTED, True).pack(fill="x", padx=24)
        foot = tk.Frame(sidebar, bg=PANEL)
        foot.pack(side="bottom", fill="x", padx=20, pady=22)
        button(foot, "+  Pair a phone", self.invite, "Mint.TButton").pack(fill="x", pady=(0, 18))
        label(foot, "●   Listening", 10, MINT, True).pack(fill="x")
        self.address = label(foot, address, 10, MUTED)
        self.address.pack(fill="x", pady=(4, 0))
        style = ttk.Style(root)
        style.configure("Phone.Treeview", rowheight=42, font=(FONT, 11), borderwidth=0,
                        background=PANEL, fieldbackground=PANEL, foreground=INK)
        style.map("Phone.Treeview", background=[("selected", DIM)], foreground=[("selected", MINT)])
        style.layout("Phone.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        self.devices = ttk.Treeview(sidebar, style="Phone.Treeview", columns=("name",),
                                    show="", selectmode="browse", cursor="hand2")
        self.devices.column("name", width=160, stretch=True)
        self.devices.pack(fill="both", expand=True, padx=18, pady=14)
        self.devices.bind("<<TreeviewSelect>>", lambda event: self.update())
        main = tk.Frame(root, bg=BG)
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
        self.name.pack(fill="x", pady=(4, 22))
        label(detail, "Device access", 12, bold=True).pack(fill="x", pady=(0, 10))
        self.switches = []
        for title, note, group, setter in [
                ("Apps & keyboard", "Launch apps, switch windows and tabs, type remotely", host.apps, host.set_apps),
                ("Clipboard", "Share text and images between devices", host.sharing, host.set_sharing),
                ("Connections", "Change Wi-Fi and connect paired Bluetooth devices", host.network, host.set_network),
                ("Agent", "Run tasks while Orbix is open, even if the phone disconnects", host.agents, host.set_agent),
                ("Power controls", "Lock, suspend, restart or shut down this laptop", None, host.set_power)]:
            line = tk.Frame(detail, bg=PANEL, padx=16, pady=9)
            line.pack(fill="x", pady=(0, 3))
            switch = Switch(line, lambda g=group, f=setter: self.toggle(g, f))
            switch.pack(side="right", padx=(10, 0))
            self.switches.append(switch)
            label(line, title, 11, INK, True).pack(fill="x")
            label(line, note, 9, MUTED).pack(fill="x", pady=(4, 0))
        label(detail, "Only power access stays on after Orbix closes.", 9, MUTED).pack(fill="x", pady=12)
        actions = tk.Frame(detail, bg=BG)
        actions.pack(fill="x", pady=6)
        self.open_clip = button(actions, "Open clipboard", self.clipboard)
        self.open_clip.pack(side="left")
        button(actions, "Unpair", self.revoke, "Red.TButton").pack(side="right")
        self.update()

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

    def clipboard(self):
        key = self.selected()
        if key in self.host.sharing and key in self.host.sessions.values():
            if self.viewer:
                self.viewer.close()
            self.viewer = ClipboardWindow(self.root, self.host, key)

    def invite(self):
        if self.pair:
            self.pair.lift()
            return
        win = self.pair = tk.Toplevel(self.root, bg=PANEL, padx=28, pady=24)
        win.title("Pair a phone · Orbix")
        win.protocol("WM_DELETE_WINDOW", self.dismiss)
        win.bind("<Escape>", lambda event: self.dismiss())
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
        state = (key, host.devices.get(key), key in host.sessions.values(), key in host.apps,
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


async def main(ip, port):
    root = tk.Tk()
    running = True

    def stop():
        nonlocal running
        running = False

    root.protocol("WM_DELETE_WINDOW", stop)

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

    config = Path.home() / ".config"
    legacy = config / "deskpilot"
    host = Host(legacy if (legacy / "identity.pem").exists() else config / "orbix", Controls(), approve,
                lambda name, address: approve(name, address, True))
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
    ui = Dashboard(root, host, f"{address} · {port}")
    ui.ip, ui.port = address, port
    check = 0
    try:
        while running:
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
                        ui.address.configure(text=f"{current} · {port}")
            ui.update()
            root.update()
            await asyncio.sleep(0.04)
    finally:
        server.close()
        host.close()
    root.destroy()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--ip")
    parser.add_argument("--port", type=int, default=47832)
    args = parser.parse_args()
    asyncio.run(main(args.ip, args.port))
