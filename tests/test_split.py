import asyncio
import json
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import AsyncMock, Mock, patch

from display_audio import DisplayOutput
from display_pointer import DisplayPointer
from phone_browser import launch, open_window, profile_name
from portal import Portal


class Split(TestCase):
    def test_profiles(self):
        asyncio.run(self.profiles())

    async def profiles(self):
        async def command(*args):
            if args == ("list", "short", "sinks"):
                return f"0 laptop\n1 {route.name}"
            if args == ("--format=json", "list", "sink-inputs"):
                return json.dumps(inputs)
            self.assertEqual(args[0], "move-sink-input")
            self.assertEqual(args[1], "1")
            self.assertIn(args[2], ["laptop", route.name])
            inputs[1]["sink"] = int(args[2] == route.name)

        for n in range(2052):
            label = profile_name(str(n))
            route = DisplayOutput("phone", command, label)
            route.include_shared = bool(n % 2)
            pid = 40000 + n
            family = ["brave", "chromium", "google-chrome", "microsoft-edge"][n % 4]
            app = family if n % 3 == 0 else label
            rows = [[pid, "main", family, "Video"], [pid + 1, "phone", app, "Video"]]
            inputs = [dict(index=i, sink=0, properties={"application.process.id": str(pid + i),
                      "application.process.binary": family, "media.name": "Playback"}) for i in range(2)]
            props = inputs[1]["properties"]
            if n % 5:
                props["orbix.display"] = label
                if app == label:
                    del props["application.process.id"]
            for screen, expected in [("phone", 1), ("main", 0), ("phone", 1)]:
                rows[1][1] = screen
                route.update(json.dumps({"rows": [["phone", "main"], rows]}))
                await route.sync()
                self.assertEqual([s["sink"] for s in inputs], [0, expected])
            if app == family:
                masked = props.copy()
                masked.pop("application.process.id")
                masked["orbix.display"] = label
                self.assertEqual(route.owners(masked), set())
                inputs[1]["properties"] = masked
                with self.assertRaisesRegex(RuntimeError, "Unexpected playback"):
                    await route.sync()
                inputs[1]["properties"] = props
            props["orbix.display"] = "other"
            await route.sync()
            self.assertEqual([s["sink"] for s in inputs], [0, 0])

    def test_placement_and_access(self):
        asyncio.run(self.placement())

    async def placement(self):
        session = object()
        host = SimpleNamespace(file=Path("/tmp/settings"), devices={"phone"}, apps=set(),
                               mirror=SimpleNamespace(task=session, extended=True, stopping=False,
                                                      owner="phone", audio_output="screen"))
        with patch("phone_browser.launch", return_value=[71]) as spawn, \
                patch("phone_browser.installed", return_value=("brave", "/usr/bin/brave")), \
                patch("phone_browser.kwin", new=AsyncMock(return_value=[["title", "app", "keep"]])) as kwin:
            for allowed, task in [(False, session), (True, object())]:
                if allowed:
                    host.apps.add("phone")
                self.assertIn("Enable", await open_window(host, "phone", task, "screen"))
                spawn.assert_not_called()
            self.assertIn("Separate", await open_window(host, "phone", session, "screen"))
            self.assertEqual(kwin.call_args.kwargs["placement"]["existing"], ["keep"])
            host.apps.clear()
            self.assertFalse(spawn.call_args.args[-1]())

    def test_launch_isolation(self):
        with tempfile.TemporaryDirectory() as folder, patch("phone_browser.subprocess.Popen") as spawn, \
                patch("phone_browser.psutil.process_iter", return_value=[]):
            label = profile_name("phone")
            args = ("/usr/bin/brave", Path(folder) / label, label)
            with self.assertRaises(PermissionError):
                launch(*args, lambda: False)
            spawn.assert_not_called()
            launch(*args, lambda: True)
            self.assertIn("--user-data-dir=" + str(args[1].resolve()), spawn.call_args.args[0])
            props = spawn.call_args.kwargs["env"]["PULSE_PROP"].split()
            self.assertIn("orbix.display=" + label, props)
            self.assertIn("module-stream-restore.id=sink-input-by-orbix:" + label, props)

    def test_cursor(self):
        asyncio.run(self.cursor())

    async def cursor(self):
        portal = Portal(True, "smooth")
        portal.bus = SimpleNamespace(connected=True)
        portal.node = 31
        pointer = portal.pointer = DisplayPointer("phone")
        pointer.task = Mock(done=lambda: False)

        async def notify(kind, signature, *args):
            events.append(kind)
            if kind == "PointerMotionAbsolute":
                self.assertEqual(args, (31, *point))
                if ignore:
                    return
                pointer.update(json.dumps([*target, *rect]))
            if kind == "PointerMotion":
                x, y = pointer.position[:2]
                pointer.update(json.dumps([x + args[0], y + args[1], *rect]))
            if kind == "PointerButton":
                self.assertEqual(pointer.position[:2], target)

        portal.notify = notify
        for n in range(2052):
            events = []
            portal.size = (1280 + n, 720 + n % 300)
            w, h = (900, 1600) if n % 2 else (1600, 900)
            rect = [[1920, -200], [-w, 180], [0, -h], [20, 1080]][n % 4] + [w, h]
            point = [n * 17 % portal.size[0], n * 23 % portal.size[1]]
            target = [rect[i] + round(point[i] * (rect[i+2] - 1) / (portal.size[i] - 1)) for i in range(2)]
            ignore = n < 3
            pointer.relative = n % 3 == 0 and not ignore
            pointer.update(json.dumps([450, 450, *rect]))
            await portal.input("move", point)
            await portal.input("tap", point)
            self.assertEqual(events[-2:], ["PointerButton"] * 2)
            self.assertEqual(events.count("PointerMotion"), int(ignore or n % 3 == 0))
        pointer.update("[]")
        with self.assertRaises(RuntimeError):
            await portal.input("tap", point)
        pointer.update(json.dumps([450, 450, *rect]))
        portal.notify = AsyncMock()
        with self.assertRaises(RuntimeError):
            await portal.input("tap", point)
        self.assertFalse(any(call.args[0] == "PointerButton" for call in portal.notify.call_args_list))
