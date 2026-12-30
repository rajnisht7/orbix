"""Real stdio MCP + TLS + Orbix. Use isolated device state and desktop approvals."""
import asyncio
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import AsyncMock, patch

from mcp import Client, StdioServerParameters

from server import Host

SCRIPT = Path(__file__).resolve().parents[1] / ".agents/skills/orbix/scripts/orbix_mcp.py"


class Controls:
    def state(self):
        return self.levels.copy()

    def apply(self, command):
        key = command["type"]
        if key == "set_mute":
            key = "muted"
        assert key in self.levels and command["confirmed"] is True
        self.log.append((key, command["value"]))
        self.levels[key] = command["value"]
        return self.state()


def step(action, value="", when="always", match=""):
    return dict(action=action, value=str(value), when=when, match=str(match))


def cases(v, b):
    start = [step("volume", v), step("brightness", b)]
    base = [("volume", v), ("brightness", b)]
    actions = [
        ([step("mute_on", when="volume_above", match=45),
          step("mute_off", when="unmuted")], [("muted", v > 45)]),
        ([step("volume_by", "-5"), step("mute_on", when="brightness_above", match=55)],
         [("volume", v - 5)] + ([("muted", True)] if b > 55 else [])),
        ([step("match_level", "brightness|volume"), step("brightness_by", "5")],
         [("brightness", v), ("brightness", v + 5)]),
        ([step("volume_by", 95), step("brightness_by", -99)], [("volume", 100), ("brightness", 1)]),
        ([step("mute_on"), step("volume_by", -3, "muted"), step("mute_off", when="unmuted")],
         [("muted", True), ("volume", v - 3)]),
        ([step("check", when="brightness_below", match=b), step("volume", b, "brightness_above", b)],
         []),
        ([step("require", when="brightness_above", match=b - 1), step("volume", b),
          step("require", when="volume_below", match=b + 1)], [("volume", b)]),
        ([step("mute_on"), step("match_level", "volume|brightness"), step("mute_off")],
         [("muted", True), ("volume", b), ("muted", False)]),
        ([step("brightness_by", 3, "volume_below", 40), step("volume_by", -2, "brightness_above", b)],
         [("brightness", b + 3), ("volume", v - 2)] if v < 40 else []),
        ([step("wait_until", when="volume_above", match=v - 1), step("mute_on"),
          step("require", when="muted")], [("muted", True)]),
        ([step("brightness", 100, "unmuted"), step("brightness", 1, "muted"),
          step("volume_by", 4)], [("brightness", 100), ("volume", v + 4)]),
        ([step("volume", b), step("brightness", v), step("match_level", "brightness|volume"),
          step("mute_on", when="volume_below", match=50)],
         [("volume", b), ("brightness", v), ("brightness", b)] + ([("muted", True)] if b < 50 else [])),
    ]
    for steps, log in actions:
        yield start + steps, base + log


    # Cross the same 256 initial settings with desktop and media decisions.
    guards = [
        ("volume_below", 45, v < 45),
        ("brightness_above", 49, b > 49),
        ("app_missing", "Editor", False),
        ("app_open", "Editor", True),
        ("media_paused", "", v <= b),
        ("media_playing", "", v > b),
    ]
    browser = ["brave", "firefox", "edge", "chrome", "chromium"][(b + v // 5) % 5]
    for index, (guard, match, applies) in enumerate(guards):
        for op in ("launch", "browse"):
            target = "Editor" if op == "launch" else f"{browser}|normal|youtube|linux ऑडियो {index}"
            effect = ("launch", "editor.desktop") if op == "launch" else (
                "browser", (browser, "normal", "https://www.youtube.com/results?search_query=linux+%E0%A4%91%E0%A4%A1%E0%A4%BF%E0%A4%AF%E0%A5%8B+" + str(index)))
            yield (start + [step("require", when="app_open", match="Editor"),
                            step(op, target, guard, match), step("mute_on", when="media_playing"),
                            step("brightness_by", 1)],
                   base + ([effect] if applies else []) +
                   ([("muted", True)] if v > b else []) + [("brightness", b + 1)])


def devices(host, device):
    from contextlib import ExitStack
    from types import SimpleNamespace

    import browse

    async def discover():
        return [SimpleNamespace(status="Playing" if device.levels["volume"] > device.levels["brightness"] else "Paused")]

    async def visit(value, allowed):
        allowed()
        device.log.append(("browser", browse.parse(value)))
        return "Simulated browser"

    def launch(path):
        device.log.append(("launch", path))

    stack = ExitStack()
    stack.enter_context(patch("tasks.installed", lambda: [("Editor", "editor", "editor.desktop")]))
    stack.enter_context(patch("tasks.launch", launch))
    stack.enter_context(patch("workflow.windows", AsyncMock(return_value=[("Draft", "Editor", "id", True)])))
    stack.enter_context(patch("pages.visit", visit))
    stack.enter_context(patch.object(host.media.mpris, "discover", discover))
    return stack


async def run(home):
    device = Controls()
    device.levels = dict(volume=20, brightness=50, muted=False)
    host = Host(home / ".config/orbix", device, None)
    host.devices["phone"] = "Test"
    host.set_apps("phone", True)
    host.set_agent("phone", True)
    approvals = []

    async def approve(owner, preview):
        assert owner == "phone"
        approvals.append(preview["steps"])
        return True

    await host.skill.start("phone", True, approve)
    params = StdioServerParameters(command=sys.executable, args=["-I", str(SCRIPT)],
                                   env={"HOME": str(home), "PATH": os.environ["PATH"]})
    count = 0
    seen = set()
    try:
        async with Client(params) as client:
            async def call(op, **args):
                response = await client.call_tool("orbix_" + op, args)
                assert not response.is_error, (count, op, response.content)
                return response.structured_content

            names = {row.name for row in (await client.list_tools()).tools}
            assert len(names) == 12, names
            with patch.object(host.media.mpris, "discover", AsyncMock(return_value=[])):
                assert "volume" in (await call("discover"))["actions"]
            fixtures = devices(host, device)
            for v in range(10, 90, 5):
                for b in range(15, 95, 5):
                    for steps, expected in cases(v, b):
                        key = json.dumps(steps)
                        assert key not in seen
                        seen.add(key)
                        device.levels = dict(volume=20, brightness=50, muted=False)
                        device.log = []
                        prepared = await call("prepare", steps=steps)
                        assert not device.log and prepared["preview"]["steps"] == steps
                        ticket = prepared["ticket"]
                        result = await call("run", ticket=ticket)
                        if count % 16 == 0:
                            assert (await call("run", ticket=ticket))["id"] == result["id"]
                        assert approvals == [steps]
                        approvals.clear()
                        async with asyncio.timeout(4):
                            while True:
                                data = await call("result", ticket=ticket)
                                assert data["id"] == result["id"]
                                if data["state"] not in ("running", "pending"):
                                    break
                                await asyncio.sleep(.005)
                        assert data["state"] == "completed", (steps, data)
                        assert device.log == expected, (steps, device.log, expected)
                        assert device.levels == {"volume": 20, "brightness": 50, "muted": False} | {k: val for k, val in expected if k in device.levels}
                        count += 1
                print(count, "verified", flush=True)
            assert count == len(seen) == 6144
            fixtures.close()
    finally:
        host.close()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Enable assertions")
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(run(Path(folder)))
