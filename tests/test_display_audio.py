import asyncio
import json
from types import SimpleNamespace
from unittest import TestCase, IsolatedAsyncioTestCase
from unittest.mock import Mock, AsyncMock, patch

from display_audio import DisplayOutput, locations, new_output
from streams import Streams


class Routing(TestCase):
    def test_devices(self):
        before = {"HDMI-1", "Virtual-Old"}
        for i in range(2052):
            name = f"Virtual-{i}"
            self.assertEqual(new_output(before, before | {name}), name)
            self.assertIsNone(new_output(before, before | {name, "DP-2"}))
            self.assertIsNone(new_output(before, before | {"DP-1"}))
            self.assertIsNone(new_output(before, {name}))

    def test_browser_ancestry(self):
        with patch("display_audio.psutil.Process", side_effect=lambda p: SimpleNamespace(ppid=lambda: p - 1)):
            for pid in range(30, 2082):
                windows = {pid: {"laptop"}, pid + 2: {"phone"}}
                self.assertEqual(locations(windows, pid + 5), {"phone"})
                windows[pid + 2].add("laptop")
                self.assertEqual(locations(windows, pid + 5), {"laptop", "phone"})
                self.assertFalse(locations(windows, pid + 12))

    def test_moving_players(self):
        asyncio.run(self.exercise())

    async def exercise(self):
        async def call(*args):
            if args == ("list", "short", "sinks"):
                return "0 internal\n1 hdmi\n2 " + route.name
            if args == ("--format=json", "list", "sink-inputs"):
                return json.dumps(streams)
            self.assertEqual(args[0], "move-sink-input")
            target = next(item for item in streams if str(item["index"]) == args[1])
            self.assertEqual(target["index"], i)
            target["sink"] = ["internal", "hdmi", route.name].index(args[2])

        route = DisplayOutput("phone", call)
        for i in range(2052):
            pid = i + 100
            streams = [dict(index=i, client=pid, sink=i % 2, properties={"application.process.id": str(pid)}),
                       dict(index=i + 1, client=pid + 1, sink=0, properties={"application.process.id": pid + 1}),
                       dict(index=i + 2, client=pid + 2, sink=1, properties={})]
            for screen, expected, state in [(["pc"], i % 2, 0), (["phone"], 2, 1),
                                            (["pc", "phone"], i % 2, 2), (["phone"], 2, 1)]:
                windows = [[pid, name] for name in screen] + [[pid + 1, "pc"]]
                route.update(json.dumps({"rows": [["pc", "phone"], windows]}))
                await route.sync()
                await route.sync()
                self.assertEqual([row["sink"] for row in streams], [expected, 0, 1])
                self.assertEqual(route.status, state)
            await route.close()
            self.assertEqual(streams[0]["sink"], i % 2)
            self.assertFalse(route.moved)


class Access(IsolatedAsyncioTestCase):
    async def test_denied(self):
        streams = Streams()
        writer = Mock()
        writer.get_extra_info.return_value = ("127.0.0.1", 42)
        writer.is_closing.return_value = False
        for case in ("unpaired", "other", "closing", "unsupported", "pending", "inactive", "legacy", "background", "deny"):
            mirror = SimpleNamespace(main=writer, extended=case != "inactive", stopping=case == "closing",
                                     control=None if case == "pending" else False, task=object(),
                                     audio_output=None if case == "unsupported" else "Virtual-1",
                                     owner="other" if case == "other" else "k")
            host = SimpleNamespace(mirror=mirror, devices={} if case == "unpaired" else {"k": "test"},
                                   approvals={}, sessions={writer: "k"})
            streams.approve = AsyncMock(return_value=False)
            send = AsyncMock()
            with patch("streams.Device.start") as start:
                await streams.serve(host, "k", "display_audio", asyncio.StreamReader(), writer, send,
                                    realtime=case != "legacy", background=case == "background")
                start.assert_not_called()
                self.assertIn("error", send.await_args.args[1])
                self.assertIsNone(streams.display_task)
                self.assertFalse(streams.active)
                self.assertEqual(streams.approve.await_count, int(case == "deny"))

    async def test_output_switch_and_revocation(self):
        streams = Streams()
        writer = Mock()
        writer.get_extra_info.return_value = ("127.0.0.1", 42)
        writer.is_closing.return_value = False
        mirror = SimpleNamespace(main=writer, extended=True, stopping=False, control=False,
                                 task=object(), audio_output="Virtual-1", owner="k")
        host = SimpleNamespace(mirror=mirror, devices={"k": "test"}, approvals={"k": {"listen"}},
                               sessions={writer: "k"})

        async def start(device):
            device.route = route
            device.proc = SimpleNamespace(stdout=asyncio.StreamReader(), stdin=None,
                                          kill=Mock(), communicate=AsyncMock())

        with patch("streams.Device.start", start):
            for mode in ("cancel", "invalid", "laptop", "display closed", "approval revoked"):
                route = SimpleNamespace(sync=AsyncMock(), close=AsyncMock(), status=0, follow=asyncio.Event().wait)
                ready = asyncio.Event()
                reader = asyncio.StreamReader()

                async def send(_, reply):
                    self.assertTrue(reply["displayAudio"])
                    ready.set()

                task = asyncio.create_task(streams.serve(host, "k", "display_audio", reader, writer,
                                                          send, realtime=True))
                async with asyncio.timeout(3):
                    await ready.wait()
                    route.sync.assert_not_awaited()
                    if mode == "cancel":
                        reader.feed_eof()
                    elif mode == "invalid":
                        reader.feed_data(b"?")
                    else:
                        reader.feed_data(b"!")
                        while "listen" not in streams.ready:
                            if task.done():
                                self.fail((mode, task.result(), route.sync.await_count))
                            await asyncio.sleep(.001)
                        streams.end_display(object())
                        self.assertFalse(task.cancelling())
                        if mode == "display closed":
                            streams.end_display(mirror.task)
                        elif mode == "approval revoked":
                            streams.stop(kind="listen")
                        else:
                            reader.feed_eof()
                    result, = await asyncio.gather(task, return_exceptions=True)
                    self.assertTrue(result is None or isinstance(result, asyncio.CancelledError))
                    route.close.assert_awaited_once()
                    self.assertEqual(route.sync.await_count, int(mode not in ("cancel", "invalid")))
                    self.assertIsNone(streams.display_task)
                    self.assertFalse(streams.ready or streams.active)
