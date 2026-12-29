"""Exercise the scheduler, desktop discovery and laptop alerts."""
import asyncio
import json
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import app_actions
import observations
from notifications import Bridge, Session
from server import Host

CASES = 2050


class Writer:
    def __init__(self):
        self.transport = SimpleNamespace(get_write_buffer_size=lambda: 0)
        self.data = []
        self.closed = False

    def close(self):
        self.closed = True

    def is_closing(self):
        return self.closed

    def write(self, packet):
        self.data.append(json.loads(packet))


def alerts():
    bridge = Bridge()
    for i in range(CASES):
        writer = Writer()
        phone = bridge.sessions["a"] = Session(writer)
        peer = bridge.sessions["b"] = Session(Writer())
        body = "क्या हाल है?"
        title = "Room " + "-".join(str(i))
        bridge.poll("", False)
        args = [i+1, "Chat", 0, "", title, body, ["inline-reply", "Reply", "done", "Done", "default", ""], {}, 0]
        bridge.notify(args)
        stale = writer.data[-1]["id"]
        bridge.notify(args)
        key = writer.data[-1]["id"]
        assert writer.data[-1]["reply"] and stale != key
        bridge.answer(peer, key, body)
        bridge.answer(phone, stale, body)
        assert not bridge.queue
        bridge.answer(phone, key, body)
        job = json.loads(bridge.poll("", False))
        assert job == dict(number=i+1, title=title, id=key, text=body)
        assert not phone.desktop and not peer.desktop
        bridge.answer(phone, key, body)
        assert not bridge.poll(key, True) and writer.data[-1] == dict(op="result", ok=True)
        assert not bridge.sent
        bridge.notify(args)
        packet = writer.data[-1]
        assert packet["actions"] == {"default": "Open on laptop", "done": "Done"}
        key = packet["id"]
        bridge.answer(phone, key, action="not-advertised")
        bridge.answer(peer, key, action="done")
        assert not bridge.queue
        action = "done" if i % 2 else "default"
        bridge.answer(phone, key, action=action)
        assert json.loads(bridge.poll("", False)) == dict(number=i+1, title=title, id=key, action=action)
        assert not bridge.poll(key, True)
        args[5] = str(100000 + i)
        bridge.notify(args)
        assert not phone.desktop
        bridge.close()
        assert writer.closed
    print(f"{CASES} laptop alert, reply and action sequences passed")


async def run(folder):
    history = []
    def apply(message):
        field, value = message["type"], message["value"]
        history.append((field, value, tasks.jobs[0]["progress"]))
        return {field: value}

    host = Host(folder, SimpleNamespace(apply=apply), None)
    host.devices = {"a": "phone", "b": "other"}
    host.set_agent("a", True)
    host.set_apps("a", True)
    tasks, routines = host.tasks, host.routines
    path = folder / "test.desktop"
    async def windows():
        return []
    def fallback(target, control, allowed):
        assert target == path and control == "" and allowed()
        history.append(tasks.jobs[0]["progress"])
    def missing(target):
        assert target == path
        raise FileNotFoundError(2, "missing", "gio")
    def step(action, value):
        return dict(action=action, value=str(value), when="always", match="")
    def commit(rows):
        routines.rows = rows

    with patch.object(tasks, "save", lambda: None), patch.object(routines, "commit", commit), \
            patch("observations.windows", windows), patch("tasks.launch", missing):
        old = {}
        for i in range(CASES):
            name, control = f"Demo {i}", f"Open-{i}"
            desktop = f"org.test.demo{i}"
            path.write_text(f"[Desktop Entry]\nType=Application\nName={name}\nExec=/bin/true\n"
                            f"Actions={control};\n[Desktop Action {control}]\nName=Open\nExec=/bin/true\n")
            def installed():
                return [(name, desktop, path)]
            with patch("observations.installed", installed):
                result = await observations.inspect("app", name, lambda: True)
                assert result["controls"] == [control] and result["installed"] and not result["ambiguous"]
                try:
                    app_actions.controls(path, "NotListed", lambda: True)
                    raise AssertionError("unlisted action")
                except ValueError:
                    pass
            volume, brightness = i % 101, i // 101 + 1
            steps = [step("volume", volume), step("launch", desktop), step("brightness", brightness)]
            request = dict(old, op="routine_save", name=name, confirmed=True, action="workflow", value=json.dumps(steps))
            routines.handle("a", request)
            old, = routines.handle("a", dict(op="routine_list"))
            assert not routines.handle("b", dict(op="routine_list"))
            history.clear()
            with patch("tasks.installed", installed), patch("tasks.app_actions.controls", fallback):
                key = routines.handle("a", dict(old, op="routine_run", confirmed=True))
                await tasks.timers[key]
            job = tasks.jobs[0]
            assert job["state"] == "completed", job
            assert job["routine"] == old["id"] and "via exact desktop ID via desktop API" in job["reason"]
            assert history == [("volume", volume, "Step 1 of 3 · volume"), "Launcher missing · using desktop API",
                               ("brightness", brightness, "Step 3 of 3 · brightness")], history
            assert "progress" not in job
    print(f"{CASES} three-step routines passed, each checked GIO discovery, recovery and live progress")


if __name__ == "__main__":
    alerts()
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(run(Path(tmp)))
