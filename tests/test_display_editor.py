"""Touch, focus and keystroke routing on a virtual output."""
import asyncio
import json
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

import display_editor as ed
from mirror import Live

ROW = ["w", 12, -900, 100, 900, 1600, -800, 140, 500, 700]
FIELD = [":1.2", "/edit"]


class TestEditor(IsolatedAsyncioTestCase):
    def setUp(self):
        self.host = SimpleNamespace(focus_lock=asyncio.Lock(), keyboard=Mock(),
                                    apps={"phone"}, devices={"phone"})
        self.writer = Mock()
        self.writer.is_closing.return_value = False
        self.editor = ed.Editor(self.host, "phone", "Virtual-1", (450, 800), self.writer)
        self.editor.row = ROW
        self.editor.tree = Mock()

    def test_coordinates(self):
        for i in range(3072):
            x, y = i % 450, (i * 11) % 800
            points = list(ed.coordinates(ROW, (x, y), (450, 800)))
            if 50 <= x < 300 and 20 <= y < 370:
                self.assertEqual(points, [[2*x-100, 2*y-40, 1], [2*x-900, 2*y+100, 0]])
            else:
                self.assertFalse(points)

    def test_input(self):
        self.assertEqual(list(ed.strokes("Az! \b\n")), [
            ("A", 4), ("Z", 0), ("1", 4), ("SPACE", 0), ("BACKSPACE", 0), ("ENTER", 0)])
        self.assertEqual(len(list(ed.strokes("".join(map(chr, range(32, 127)))))), 95)
        for bad in ("", "a"*121, "\x1b", "🙂", None, True):
            with self.assertRaises(ValueError):
                list(ed.strokes(bad))

    async def test_qt_viewport(self):
        tree = self.editor.tree
        tree.get = AsyncMock(side_effect=[[ed.FOCUSED], [ed.FOCUSED | ed.EDITABLE]])
        replies = [[":1.2", "/viewport"], [":1.2", "/org/a11y/atspi/null"], SimpleNamespace(value=FIELD)]
        with patch.object(ed, "call", AsyncMock(side_effect=replies)):
            self.assertEqual(await ed.hit(tree, ["a", "/frame"], [20, 10, 1]), FIELD)

    async def test_app_and_focus(self):
        tree = self.editor.tree
        for pid, active, state in [(12, True, ed.FOCUSED | ed.EDITABLE),
                                   (13, True, ed.FOCUSED | ed.EDITABLE), (12, False, ed.FOCUSED),
                                   (12, True, ed.EDITABLE), (12, True, ed.FOCUSED)]:
            async def call(bus, node, member, *args):
                if member == "GetConnectionUnixProcessID":
                    return pid
                if member == "GetAccessibleAtPoint":
                    return FIELD
                raise OSError

            tree.get = AsyncMock(side_effect=lambda node, op, default: (
                [state] if op == "GetState" else [["a", "/frame"]]))
            tree.state = AsyncMock(return_value=active)
            with patch.object(ed, "call", call):
                node = await ed.locate(tree, ROW, (150, 150), (450, 800))
                self.assertEqual(node, FIELD if pid == 12 and active and state == ed.FOCUSED | ed.EDITABLE else None)

    async def test_latest_tap_wins(self):
        editor = self.editor
        with patch.object(ed, "locate", AsyncMock(return_value=FIELD)):
            editor.tap(1, (1, 2))
            editor.tap(2, (3, 4))
            await editor.probe
        self.writer.write.assert_called_once()
        self.assertEqual(json.loads(self.writer.write.call_args.args[0]), {"editor": 2, "show": True})
        editor.update("[]")
        self.assertIsNone(editor.node)
        self.assertFalse(json.loads(self.writer.write.call_args.args[0])["show"])

    async def test_lost_focus_and_permission(self):
        e = self.editor
        e.node, e.serial = FIELD, 5
        e.submit(4, "old")
        self.host.apps.clear()
        e.submit(5, "denied")
        self.assertTrue(e.queue.empty())
        self.assertIsNone(e.node)
        self.host.apps.add("phone")
        e.node = FIELD
        e.submit(5, "ab")
        with patch.object(ed, "focused", AsyncMock(side_effect=[True, False])):
            worker = asyncio.create_task(e.type_keys())
            try:
                async with asyncio.timeout(1):
                    while e.node:
                        await asyncio.sleep(.001)
                self.host.keyboard.press.assert_called_once()
                self.assertEqual(self.host.keyboard.press.call_args.args[:2], ("A", 0))
            finally:
                worker.cancel()
                await asyncio.gather(worker, return_exceptions=True)

    async def test_independent_contact(self):
        source = SimpleNamespace(input=AsyncMock())
        live = Live(source, self.writer)
        live.editor = Mock()
        live.queue_touch("press", [2, 3])
        live.queue_touch("move", [3, 5])
        live.queue_touch("release", None, 1)
        live.queue_touch("press", [7, 8])
        live.queue_touch("release", None, 2)
        worker = asyncio.create_task(live.deliver_touch())
        await asyncio.sleep(0)
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)
        live.editor.tap.assert_called_once_with(2, [7, 8])
        self.assertEqual(source.input.await_count, 5)

    async def test_cursor_and_ack(self):
        source = SimpleNamespace(profile="light", control=True, size=(500, 300), input=AsyncMock())
        live = Live(source, self.writer)
        live.editor = Mock()
        await live.slots.acquire()
        read = AsyncMock(side_effect=[dict(op="tap", x=.5, y=.5, editor=1),
                                     dict(op="ime", editor=1, text="Hi"), dict(op="ack"), EOFError])
        with self.assertRaises(EOFError):
            await live.commands(None, read)
        live.editor.tap.assert_called_once_with(1, [250, 150])
        live.editor.submit.assert_called_once_with(1, "Hi")
        source.input.assert_awaited_once_with("tap", [250, 150])

    async def test_focus_signal_without_hit_testing(self):
        editor = self.editor
        signal = SimpleNamespace(message_type=ed.MessageType.SIGNAL, sender=FIELD[0], path=FIELD[1],
                                 interface="org.a11y.atspi.Event.Object", member="StateChanged",
                                 body=["focused", 1])
        editor.event(signal)
        self.assertIsNone(editor.recent)
        editor.begin()
        editor.event(signal)
        with patch.object(ed, "process", AsyncMock(return_value=ROW[1])), \
                patch.object(ed, "focused", AsyncMock(return_value=True)), \
                patch.object(ed, "locate", AsyncMock(return_value=None)) as locate:
            editor.tap(15, [150, 150])
            await editor.probe
            self.assertEqual(editor.node, FIELD)
            locate.assert_not_called()
            self.assertIsNone(await editor.resolve(ROW, [0, 0]))
            self.assertIsNone(await editor.resolve(["other", 313] + ROW[2:], [150, 150]))
            signal.body[1] = 0
            editor.event(signal)
            self.assertIsNone(editor.node)
            self.assertIsNone(editor.recent)
            self.assertEqual(json.loads(self.writer.write.call_args.args[0]), {"editor": 15, "show": False})

    async def test_caret_and_next_contact(self):
        editor = self.editor
        editor.begin()
        editor.event(SimpleNamespace(message_type=ed.MessageType.SIGNAL, sender=FIELD[0], path=FIELD[1],
                     interface="org.a11y.atspi.Event.Object", member="TextCaretMoved", body=[]))
        self.assertEqual(editor.recent[1], FIELD)
        editor.begin()
        self.assertIsNone(editor.recent)
        bus = Mock(call=AsyncMock())
        await editor.listen(bus)
        self.assertEqual([c.args[0].member for c in bus.call.await_args_list],
                         ["AddMatch", "RegisterEvent"] * 2)

    def test_caret_filter(self):
        from PIL import Image, ImageDraw

        for dark in (False, True):
            background, ink = (0, 255) if dark else (255, 0)
            base = Image.new("L", (320, 80), background)
            for x in (0, 35, 170, 315):
                for width in range(1, 6):
                    for height in (3, 7, 11, 16, 24, 42, 63):
                        changed = base.copy()
                        top = 40 - height // 2
                        ImageDraw.Draw(changed).rectangle((x, top, x+width-1, top+height-1), ink)
                        expected = width <= 4 and 7 <= height <= 60 and height >= width * 4
                        self.assertEqual(ed.caret_changed((base, 40), (changed, 40)), expected)
                        self.assertFalse(ed.caret_changed((base, 0), (changed, 0)))
                        self.assertFalse(ed.caret_changed((changed, 40), (changed, 40)))

    async def test_blink_only_inside_focused_window(self):
        from PIL import Image, ImageDraw
        from io import BytesIO

        editor = self.editor
        frames = []
        for color in ("white", "black"):
            image = Image.new("RGB", (450, 800), "white")
            ImageDraw.Draw(image).line((60, 140, 60, 160), color)
            buffer = BytesIO()
            image.save(buffer, "JPEG", quality=65)
            frames.append(buffer.getvalue())
        self.assertIsNone(ed.caret_band(frames[0], ROW, (0, 0), editor.size))
        editor.tree = None
        editor.frame = frames[0]
        editor.begin()
        editor.tap(10, (150, 150))
        asyncio.get_running_loop().call_later(.48, setattr, editor, "frame", frames[1])
        await editor.probe
        self.assertIs(editor.node, ed.CARET)
        editor.update("[]")
        editor.submit(10, "late")
        self.assertIsNone(editor.node)
        self.assertEqual(editor.queue.qsize(), 1)
        self.assertEqual(editor.queue.get_nowait()[2], [])

    async def test_no_accessibility_bus(self):
        editor = self.editor
        ready = asyncio.Event()

        async def watch(changed, editor):
            ready.set()
            await asyncio.Future()

        with patch.object(ed, "kwin", watch), patch.object(ed, "MessageBus", side_effect=OSError):
            job = asyncio.create_task(editor.run())
            await asyncio.wait_for(ready.wait(), 1)
            await asyncio.sleep(0)
            self.assertFalse(job.done())
            self.assertIsNone(editor.tree)
            job.cancel()
            await asyncio.gather(job, return_exceptions=True)
            self.assertIsNone(editor.row)
