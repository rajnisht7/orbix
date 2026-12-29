import asyncio
import json
from types import SimpleNamespace
from unittest import TestCase, IsolatedAsyncioTestCase
from unittest.mock import patch, AsyncMock

from display_audio import DisplayOutput, playing_titles
from mirror import action
from portal import Portal


class Browser(TestCase):
    def test_streams_follow_windows(self):
        asyncio.run(self.scenarios())

    async def scenarios(self):
        async def command(*args):
            if args == ("list", "short", "sinks"):
                return f"0 internal\n1 {route.name}"
            if args == ("--format=json", "list", "sink-inputs"):
                return json.dumps(streams)
            self.assertEqual(args[0], "move-sink-input")
            self.assertIn(args[2], ["internal", route.name])
            streams[int(args[1])]["sink"] = int(args[2] == route.name)

        route = DisplayOutput("phone", command)

        async def titles():
            return hints

        with patch("display_audio.playing_titles", titles):
            for n in range(2052):
                a, b = f"Main clip {n}", f"Episode {n}"
                pid = 5000 + n
                windows = [[pid, "pc", "brave-browser", a + " - YouTube - Brave"],
                           [pid, "phone", "com.brave.Browser.brave", "(2) " + b + " - YouTube - Brave"]]
                route.update(json.dumps({"rows": [["phone", "pc"], windows]}))
                props = {"application.process.binary": "brave", "media.name": "Playback"}
                if n % 2:
                    props["application.process.id"] = str(pid)
                streams = [dict(index=0, sink=0, client=n, properties=props)]
                hints = {pid: {b}}
                await route.sync()
                self.assertEqual((streams[0]["sink"], route.status), (1, 1))
                hints = {pid: {a}}
                await route.sync()
                self.assertEqual((streams[0]["sink"], route.status), (0, 0))
                hints = {pid + 1: {b}}
                await route.sync()
                self.assertEqual((streams[0]["sink"], route.status), (0, 2))
                route.include_shared = True
                await route.sync()
                self.assertEqual((streams[0]["sink"], route.status), (1, 3))
                route.include_shared = False
                streams.append(dict(index=1, sink=0, client=n, properties=dict(props)))
                hints = {pid: {b}}
                await route.sync()
                self.assertEqual([s["sink"] for s in streams], [0, 0])
                props["media.name"] = b
                streams[1]["properties"]["media.name"] = a
                await route.sync()
                self.assertEqual([s["sink"] for s in streams], [1, 0])
                route.update(json.dumps({"rows": [["phone", "pc"], windows[1:]]}))
                await route.sync()
                self.assertEqual([s["sink"] for s in streams], [1, 1])
                route.update(json.dumps({"rows": [["phone", "pc"], windows[:1]]}))
                await route.sync()
                self.assertEqual([s["sink"] for s in streams], [0, 0])
                self.assertFalse(route.moved)


class Cursor(IsolatedAsyncioTestCase):
    async def test_title_ownership(self):
        with patch("media.Mpris") as fake:
            mpris = fake.return_value
            mpris.discover = AsyncMock(return_value=[
                SimpleNamespace(status="Paused", title="Ignore", owner=":1.9"),
                SimpleNamespace(status="Playing", title="Current", owner=":1.7")])
            mpris.call = AsyncMock(return_value=SimpleNamespace(body=[77]))
            self.assertEqual(await playing_titles(), {77: {"Current"}})
            self.assertEqual(mpris.call.await_args.args[-1], [":1.7"])
            mpris.call.side_effect = TimeoutError()
            self.assertEqual(await playing_titles(), {})
            self.assertEqual(mpris.close.call_count, 2)

    async def test_pointer_matrix(self):
        output = Portal(True, "smooth")
        output.node = 81
        output.bus = SimpleNamespace(connected=True, disconnect=lambda: None)
        events = []

        async def notify(name, signature, *values):
            events.append((name, values))

        output.notify = notify
        for n in range(2052):
            width, height = 800 + n, 410 + n % 600
            for op in ("move", "press", "move", "release"):
                msg = dict(op=op, x=n / 2051, y=1)
                for control, cursor in [(False, True), (True, False)]:
                    with self.assertRaises(ValueError):
                        action(msg, control, (width, height), cursor)
                name, point = action(msg, True, (width, height), True)
                await output.input(name, point)
            self.assertEqual(len(events), 5)
            self.assertEqual(events[0][1], (81, int(n / 2051 * width) if n < 2051 else width - 1, height - 1))
            self.assertEqual(events[2], ("PointerButton", (272, 1)))
            self.assertEqual(events[-1], ("PointerButton", (272, 0)))
            events.clear()
        await output.input("press", (20, 5))
        await output.close()
        self.assertEqual(events[-1], ("PointerButton", (272, 0)))
