import asyncio
import json
import os
import secrets
import subprocess
import tempfile
from pathlib import Path

from dbus_next import Message, MessageType
from dbus_next.aio import MessageBus
from dbus_next.service import ServiceInterface, method


class WindowReply(ServiceInterface):
    def __init__(self, ticket):
        super().__init__("dev.deskpilot.Windows")
        self.ticket = ticket
        self.response = asyncio.get_running_loop().create_future()

    @method()
    def Reply(self, ticket: 's', payload: 's'):
        if secrets.compare_digest(ticket, self.ticket) and not self.response.done():
            self.response.set_result(payload)


async def kwin(target="", factory=MessageBus):
    ticket = secrets.token_hex(16)
    receiver = WindowReply(ticket)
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
        variables = {"ticket": ticket, "target": target, "destination": bus.unique_name}
        with tempfile.TemporaryDirectory(prefix="deskpilot-") as folder:
            script = Path(folder) / "switch.js"
            header = "".join(f"const {k} = {json.dumps(v)};\n" for k, v in variables.items())
            script.write_text(header + source)
            try:
                number, = await call("loadScript", "ss", [str(script), label])
                if number < 0:
                    raise OSError("KWin rejected script")
                await call("run", script=number)
                data = json.loads(await asyncio.wait_for(receiver.response, 2))
                if target and not data["switched"]:
                    raise OSError("Window closed")
                return data["rows"]
            finally:
                await call("unloadScript", "s", [label])
    finally:
        bus.unexport("/Orbix")
        bus.disconnect()


def x11(target=""):
    output = subprocess.check_output(["wmctrl", "-lx"], text=True, errors="replace", timeout=3)
    active = None
    try:
        value = subprocess.check_output(["xprop", "-root", "_NET_ACTIVE_WINDOW"], text=True, timeout=1)
        active = int(value.split()[-1], 16)
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        pass
    rows = []
    for line in output.splitlines():
        fields = line.split(None, 4)
        if len(fields) == 5 and fields[1] != "-1":
            rows.append([fields[4], fields[2], fields[0], int(fields[0], 16) == active])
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
