"""Run with PROBE_CP and a disposable Chromium desktop."""
import asyncio
import itertools
import json
import os
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace

from private_tab import CONTROLS
from tasks import Tasks


async def run(folder):
    host = SimpleNamespace(devices={"phone"}, agents={"phone"}, apps={"phone"})
    tasks = Tasks(host, folder)
    thread = "a" * 32
    commands = {"make it full  screen": "fullscreen", "maximize the window": "maximized",
                "minimize it": "minimized", "restore the window": "normal"}

    async def submit(plan, resume=True):
        tasks.submit("phone", dict(plan, confirmed=True, op="add", thread=thread, resume=resume))
        job = tasks.jobs[0]
        await tasks.timers[job["id"]]
        assert job["state"] == "completed", job
        return job["reason"]

    await submit(dict(action="browse", value="chromium|private|home|-"), False)
    tab = tasks.private_tabs.tabs["phone", thread]
    try:
        catalog = dict(actions=["private_window"], tools={"private_window": list(CONTROLS)}, conditions=["always"])
        requests = [dict(text=text, route="chromium|private") for text in commands]
        data = "".join(json.dumps(row) + "\n" for row in [catalog, *requests])
        raw = await asyncio.to_thread(subprocess.check_output,
                                     ["java", "-ea", "-cp", os.environ["PROBE_CP"],
                                      "dev.deskpilot.remote.DesktopRequests"], input=data, text=True)
        plans = dict(zip(commands, map(json.loads, raw.splitlines()), strict=True))
        for pair in itertools.product(commands, repeat=2):
            for request in pair:
                reason = await submit(plans[request])
                info = await tab.call("Browser.getWindowForTarget", targetId=tab.target)
                assert info["bounds"]["windowState"] == commands[request], request
                assert reason == "Verified window state: " + commands[request], reason
        print("All 16 private window state pairs verified")
    finally:
        tasks.close()
        await tab.cleanup


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(run(Path(tmp)))
