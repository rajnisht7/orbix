import asyncio
import json
import os
import re
import secrets
import subprocess
import tempfile
from pathlib import Path

from dbus_next import Message, MessageType
from dbus_next.aio import MessageBus
from dbus_next.service import ServiceInterface, method


class WindowReply(ServiceInterface):
    def __init__(self, ticket, changed=None):
        super().__init__("dev.deskpilot.Windows")
        self.ticket = ticket
        self.changed = changed
        self.response = asyncio.get_running_loop().create_future()

    @method()
    def Reply(self, ticket: 's', payload: 's'):
        if not secrets.compare_digest(ticket, self.ticket):
            return
        if self.changed:
            self.changed(payload)
        if not self.response.done():
            self.response.set_result(payload)


async def kwin(target="", factory=MessageBus, changed=None, identity=False,
               audio_outputs=False, placement=None, pointer=None, editor=None):
    ticket = secrets.token_hex(16)
    receiver = WindowReply(ticket, changed)
    bus = await asyncio.wait_for(factory().connect(), 2)
    bus.export("/Orbix", receiver)

    async def call(member, signature="", body=None, script=None):
        path, interface = "/Scripting", "org.kde.kwin.Scripting"
        if script is not None:
            path, interface = f"/Scripting/Script{script}", "org.kde.kwin.Script"
        response = await asyncio.wait_for(bus.call(Message(
            destination="org.kde.KWin", path=path, interface=interface,
            member=member, signature=signature, body=body or [])), 2)
        if response.message_type == MessageType.ERROR:
            raise OSError(response.error_name)
        return response.body

    label = "deskpilot-" + ticket
    try:
        source = Path(__file__).with_name("kwin.js").read_text()
        if changed and not audio_outputs and not pointer and not editor:
            source = """
                function reportFocus() {
                    const w = workspace.activeWindow;
                    const value = identity ? (w ? String(w.internalId) : "")
                                           : (w && w.normalWindow ? String(w.resourceClass) : "");
                    callDBus(destination, "/Orbix", "dev.deskpilot.Windows", "Reply", ticket, value);
                }
                workspace.windowActivated.connect(reportFocus);
                reportFocus();
            """
        variables = {"ticket": ticket, "target": target, "destination": bus.unique_name, "identity": identity}
        if editor:
            variables.update(editorOutput=editor)
        if pointer:
            variables.update(pointer=pointer)
        if placement:
            variables.update(placement=placement)
        if audio_outputs:
            variables.update(audioOutputs=True, watchAudio=changed is not None)
        with tempfile.TemporaryDirectory(prefix="deskpilot-") as folder:
            script = Path(folder) / "switch.js"
            header = "".join(f"const {k} = {json.dumps(v)};\n" for k, v in variables.items())
            script.write_text(header + source)
            try:
                number, = await call("loadScript", "ss", [str(script), label])
                if number < 0:
                    raise OSError("KWin rejected script")
                await call("run", script=number)
                payload = await asyncio.wait_for(receiver.response, 10 if placement else 2)
                if changed:
                    await bus.wait_for_disconnect()
                    return
                data = json.loads(payload)
                if target and not data["switched"]:
                    raise OSError("Window closed")
                return data["rows"]
            finally:
                if identity and changed:
                    changed("")
                await call("unloadScript", "s", [label])
    finally:
        bus.unexport("/Orbix")
        bus.disconnect()


def properties(*args):
    return subprocess.check_output(["xprop", *args], text=True, errors="replace", timeout=2)


def xprop_rows(active):
    listing = properties("-root", "_NET_CLIENT_LIST")
    if "#" not in listing:
        # Xfwm removes the list after its last window closes.
        if active == 0 and re.search(r"\b_NET_CLIENT_LIST\b", properties("-root", "_NET_SUPPORTED")):
            return []
        raise OSError("Window manager has no client list")
    rows = []
    for uid in re.findall(r"0x[0-9a-fA-F]+", listing.partition("#")[2]):
        try:
            data = properties("-id", uid, "_NET_WM_NAME", "WM_NAME", "WM_CLASS",
                              "_NET_WM_WINDOW_TYPE", "_NET_WM_STATE")
        except subprocess.CalledProcessError:
            continue
        props = {}
        for line in data.splitlines():
            key, _, value = line.partition(" = ")
            props[key.partition("(")[0]] = value.strip('"')
        if props.get("_NET_WM_WINDOW_TYPE") in ("_NET_WM_WINDOW_TYPE_DOCK", "_NET_WM_WINDOW_TYPE_DESKTOP"):
            continue
        if "_NET_WM_STATE_SKIP_TASKBAR" in props.get("_NET_WM_STATE", ""):
            continue
        app = props.get("WM_CLASS", "").replace('", "', '.')
        title = props.get("_NET_WM_NAME") or props.get("WM_NAME") or app or uid
        rows.append([title, app, f"0x{int(uid, 16):08x}", int(uid, 16) == active])
    return rows


def x11(target=""):
    try:
        output = subprocess.check_output(["wmctrl", "-lx"], text=True, errors="replace", timeout=3)
    except (OSError, subprocess.SubprocessError):
        output = ""
    active = None
    try:
        value = subprocess.check_output(["xprop", "-root", "_NET_ACTIVE_WINDOW"], text=True, timeout=1)
        match = re.search(r"0x[0-9a-fA-F]+", value)
        if match:
            active = int(match[0], 16)
    except (OSError, subprocess.SubprocessError):
        pass
    rows = []
    for line in output.splitlines():
        fields = line.split(None, 4)
        if len(fields) == 5 and fields[1] != "-1":
            rows.append([fields[4], fields[2], fields[0], int(fields[0], 16) == active])
    if not rows:
        rows = xprop_rows(active)
    if target:
        if not any(row[2] == target for row in rows):
            raise OSError("Window closed")
        subprocess.run(["wmctrl", "-ia", target], check=True, timeout=3)
    return rows


async def windows(target=""):
    if "KDE" in os.getenv("XDG_CURRENT_DESKTOP", "").upper() or os.getenv("KDE_FULL_SESSION"):
        try:
            return await kwin(target)
        except Exception as error:
            if os.getenv("WAYLAND_DISPLAY"):
                raise OSError("KWin unavailable") from error
    if os.getenv("WAYLAND_DISPLAY"):
        raise OSError("Requires Plasma 6 on Wayland")
    return await asyncio.to_thread(x11, target)


async def watch_focus(changed):
    if "KDE" in os.getenv("XDG_CURRENT_DESKTOP", "").upper() or os.getenv("KDE_FULL_SESSION"):
        try:
            await kwin(changed=changed)
        except Exception:
            changed("")
    if os.getenv("WAYLAND_DISPLAY"):
        changed("")
        return
    proc = await asyncio.create_subprocess_exec(
        "xprop", "-spy", "-root", "_NET_ACTIVE_WINDOW",
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    try:
        while line := await proc.stdout.readline():
            match = re.search(rb"0x[0-9A-Fa-f]+", line)
            if not match or int(match[0], 16) == 0:
                changed("")
                continue
            try:
                data = await asyncio.to_thread(properties, "-id", match[0].decode(), "WM_CLASS")
                changed(data.partition(" = ")[2])
            except (OSError, subprocess.SubprocessError):
                changed("")
    finally:
        if proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
        await proc.wait()
        changed("")
