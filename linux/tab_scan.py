"""Use window titles when AT-SPI cannot list tabs."""
import asyncio
from dataclasses import dataclass

from tabs import PRIVATE

LIMIT = 48


@dataclass(frozen=True)
class Slot:
    index: int
    title: str


class WindowChanged(OSError):
    pass


class TabScan:
    def __init__(self, keyboard, windows, uid, app, allowed):
        self.keyboard = keyboard
        self.windows = windows
        self.uid = uid
        self.app = app
        self.allowed = allowed
        self.number_mod = 2 if any(n in app.lower() for n in ("firefox", "librewolf", "zen-browser")) else 1

    async def caption(self):
        if self.allowed():
            for title, app, uid, active in await self.windows():
                if uid == self.uid and app == self.app and active and title and not PRIVATE.search(title):
                    return title
        raise WindowChanged("Browser no longer active")

    async def switch(self, key, before):
        if await self.caption() != before or not self.allowed():
            raise WindowChanged("Browser changed")
        modifier = self.number_mod if key.isdigit() else 1
        await asyncio.to_thread(self.keyboard.press, key, modifier, self.allowed)
        for delay in (.10, .10, .16):
            await asyncio.sleep(delay)
            title = await self.caption()
            if title != before:
                break
        return title

    async def jump(self, index, current):
        # Ctrl+9 always selects the last tab.
        step = min(index, 8)
        current = await self.switch(str(step), current)
        for _ in range(step, index):
            current = await self.switch("PAGEDOWN", current)
        return current

    async def select(self, slot):
        await asyncio.to_thread(self.keyboard.open)
        async with asyncio.timeout(15):
            return await self.jump(slot.index, await self.caption()) == slot.title

    async def read(self):
        await asyncio.to_thread(self.keyboard.open)
        original = await self.caption()
        titles = []
        complete = False
        current = original
        deadline = asyncio.get_running_loop().time() + 14
        async with asyncio.timeout(18):
            last = await self.switch("9", current)
            current = await self.switch("1", last)
            while len(titles) < LIMIT:
                titles.append(current)
                if asyncio.get_running_loop().time() > deadline:
                    break
                following = await self.switch("PAGEDOWN", current)
                if current == last and following == titles[0]:
                    complete = True
                    current = following
                    break
                if following == titles[0] and current != last:
                    # Duplicate titles can hide a tab change. Avoid a second loop.
                    if len(titles) > 1 and titles.count(titles[0]) > 1:
                        current = following
                        break
                current = following
        if current != original and original in titles:
            async with asyncio.timeout(8):
                current = await self.jump(titles.index(original) + 1, current)
        elif current != original and original == last:
            current = await self.switch("9", current)
        active = titles.index(current) + 1 if current in titles and titles.count(current) == 1 else 0
        return [(title, i, i == active, Slot(i, title)) for i, title in enumerate(titles, 1)], complete
