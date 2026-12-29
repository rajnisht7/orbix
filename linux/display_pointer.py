"""Check portal input against the virtual screen's logical coordinates."""
import asyncio
import json

from windows import kwin


class DisplayPointer:
    def __init__(self, output):
        self.changed = asyncio.Event()
        self.position = None
        self.relative = False
        self.output = output

    def update(self, data):
        values = json.loads(data)
        self.position = values if len(values) == 6 and min(values[4:]) > 0 else None
        self.changed.set()

    async def start(self):
        self.task = asyncio.create_task(kwin(changed=self.update, pointer=self.output))
        ready = asyncio.create_task(self.changed.wait())
        try:
            await asyncio.wait((ready, self.task), timeout=1, return_when=asyncio.FIRST_COMPLETED)
            return self.position is not None and not self.task.done()
        finally:
            ready.cancel()
            await asyncio.gather(ready, return_exceptions=True)

    async def close(self):
        self.task.cancel()
        await asyncio.gather(self.task, return_exceptions=True)

    def delta(self, point, size):
        if not self.position or self.task.done():
            raise RuntimeError("Display position unavailable. Reconnect the second monitor.")
        x, y, left, top, width, height = self.position
        dx = left + round(point[0] * (width - 1) / max(1, size[0] - 1)) - x
        dy = top + round(point[1] * (height - 1) / max(1, size[1] - 1)) - y
        if left <= x < left + width and top <= y < top + height and max(abs(dx), abs(dy)) <= 1:
            return 0, 0
        return dx, dy

    async def move(self, notify, node, point, size):
        for _ in range(3):
            dx, dy = self.delta(point, size)
            if not dx and not dy:
                return
            self.changed.clear()
            if self.relative:
                await notify("PointerMotion", "dd", float(dx), float(dy))
            else:
                await notify("PointerMotionAbsolute", "udd", node, *map(float, point))
            try:
                async with asyncio.timeout(.03):
                    while self.delta(point, size) != (0, 0):
                        await self.changed.wait()
                        self.changed.clear()
                return
            except TimeoutError:
                self.relative = True
        raise RuntimeError("Pointer did not reach the phone display. Check screen layout and input access.")
