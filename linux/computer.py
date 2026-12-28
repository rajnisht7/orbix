"""One screen observation and one decision at a time."""
import asyncio
import io
import json
import re

from PIL import Image, ImageChops, ImageStat
from keyboard import CODES, MODIFIERS
from desktop_actions import chord
from dbus_next.aio import MessageBus
from tabs import Strip, call
from page_media import NAVIGATION, run as page_action
from windows import kwin

POINTER = {"move", "tap", "right", "up", "down", "drag"}
PLAIN = "1234567890-=[]\\;',./` "
SHIFT = '!@#$%^&*()_+{}|:"<>?~'
KEYS = "1 2 3 4 5 6 7 8 9 0 MINUS EQUAL LEFTBRACE RIGHTBRACE BACKSLASH SEMICOLON APOSTROPHE COMMA DOT SLASH GRAVE SPACE".split()


def sequence(op, value):
    if not isinstance(value, str) or not 1 <= len(value) <= 120:
        raise ValueError("Invalid input")
    if op == "key":
        key, flags = chord(value)
        return [[CODES[name] for i, name in enumerate(MODIFIERS) if flags & (1 << i)] + [CODES[key]]]
    if op != "type" or not re.fullmatch("[ -~]+", value):
        raise ValueError("Use printable English text")
    result = []
    for ch in value:
        shifted = ch.isupper() or ch in SHIFT
        if ch.isalpha():
            key = ch.upper()
        else:
            key = KEYS[(SHIFT if shifted else PLAIN).index(ch)]
        result.append(([CODES["LEFTSHIFT"]] if shifted else []) + [CODES[key]])
    return result


async def labels(title):
    buses = []
    try:
        async with asyncio.timeout(.45):
            session = await MessageBus().connect()
            buses.append(session)
            address = await call(session, ("org.a11y.Bus", "/org/a11y/bus"), "GetAddress", "org.a11y.Bus")
            bus = await MessageBus(bus_address=address).connect()
            buses.append(bus)
            tree = Strip(bus)
            pending = [await tree.frame(title)]
            seen, result = set(), []
            while pending and len(seen) < 120 and len(result) < 32:
                node = pending.pop(0)
                if tuple(node) in seen:
                    continue
                seen.add(tuple(node))
                role = await tree.get(node, "GetRoleName")
                if role in ("password text", "entry", "text", "terminal"):
                    continue
                if role in ("push button", "button", "check box", "menu item", "link", "radio button", "page tab"):
                    if await tree.state(node, 1 << 25):
                        name = await tree.name(node)
                        if name:
                            result.append([role, name[:60]])
                else:
                    pending.extend((await tree.get(node, "GetChildren", []))[:40])
            return result
    except Exception:
        return []
    finally:
        for bus in buses:
            bus.disconnect()


def changed(before, now, point):
    if before == now:
        return False
    a, b = (Image.open(io.BytesIO(data)).convert("RGB") for data in (before, now))
    if a.size != b.size:
        return True
    diff = ImageChops.difference(a, b)
    if point is not None:
        x, y = point
        if max(ImageStat.Stat(diff.crop((x-24, y-24, x+24, y+24))).mean) > 6:
            return True
    return max(ImageStat.Stat(diff).mean) > 4


def visible_effect(before, now):
    if before == now:
        return False
    a, b = (Image.open(io.BytesIO(data)).convert("RGB") for data in (before, now))
    if a.size != b.size:
        return False
    histogram = ImageChops.difference(a, b).convert("L").histogram()
    return sum(histogram[24:]) >= 128


async def settle(capture, before, check):
    # Fast redraws need two matching samples. Bound the wait for animated pages.
    previous = None
    clock = asyncio.get_running_loop().time
    start = clock()
    for offset in (.045, .100, .190, .330):
        await asyncio.sleep(max(0, start + offset - clock()))
        check()
        current = await capture()
        if current != before and current == previous:
            return current
        previous = current
    return previous


async def portal_text(source, keys, target, check):
    # Watch the exact window during typing, including switches within one app.
    ready = asyncio.Event()
    lost = False

    def on_focus(uid):
        nonlocal lost
        lost = lost or uid != target
        ready.set()

    watch = asyncio.create_task(kwin(changed=on_focus, identity=True))
    watch.add_done_callback(lambda _: ready.set())
    try:
        await asyncio.wait_for(ready.wait(), 3)
        for stroke in keys:
            await asyncio.sleep(0)
            if lost or watch.done():
                raise RuntimeError("Keyboard focus changed or unavailable")
            check()
            await source.stroke(stroke)
    finally:
        watch.cancel()
        await asyncio.gather(watch, return_exceptions=True)


async def serve(host, owner, source, reader, writer, read, send, rounds=None):
    from mirror import XScreen, windows
    from tab_screen import TabScreen
    scoped = isinstance(source, TabScreen)

    def check():
        if (owner not in host.devices or owner not in host.apps or owner not in host.agents
                or not source.control or writer.is_closing() or reader.at_eof()):
            raise RuntimeError("Computer control ended")

    async def focus():
        if scoped:
            return await source.focus()
        try:
            return next(((uid, title) for title, _, uid, active in await windows() if active), None)
        except (OSError, TimeoutError):
            return None

    async def capture():
        data = await source.frame("frame", None)
        if not data or len(data) > 2**21:
            raise RuntimeError("Screen unavailable")
        return data

    outcome = "initial"
    ready = last_input = None
    limit = rounds or 13
    async with asyncio.timeout(600 if limit == 33 else 300):
        for serial in range(1, limit + 1):
            check()
            target = await focus()
            frame = ready or await capture()
            ready = None
            with Image.open(io.BytesIO(frame)) as image:
                width, height = image.size
            names = await labels(target[1]) if target and isinstance(source, XScreen) else []
            info = json.dumps(names, ensure_ascii=False).encode()
            check()
            await send(writer, dict(serial=serial, size=len(frame), info=len(info), width=width,
                                    height=height, outcome=outcome, pageMedia=scoped, pageNavigation=scoped))
            writer.write(info + frame)
            await writer.drain()
            msg = await asyncio.wait_for(read(reader), 140 if rounds else 90)
            check()
            op = msg.get("op")
            if type(msg.get("serial")) is not int or msg["serial"] != serial:
                raise RuntimeError("Observation expired")
            if scoped and serial == 1 and (op in ("play_result", "down_at_end") or op in NAVIGATION):
                async def pulse():
                    check()
                    await send(writer, {"waiting": True})
                try:
                    result = await page_action(source, target, msg, check, pulse, 570 if limit == 33 else 270)
                except (ValueError, KeyError, OSError) as error:
                    raise RuntimeError("Private page unavailable. Check the tab before trying again.") from error
                check()
                if result is None:
                    await send(writer, {"visual": True})
                    continue
                await send(writer, {"mediaResult": result})
                return
            if rounds and op == "verify":
                fresh = await capture()
                stable = not await asyncio.to_thread(changed, frame, fresh, None)
                if await focus() != target:
                    raise RuntimeError("Focus changed. Completion unconfirmed.")
                check()
                if stable or serial == limit:
                    effect = last_input is None or await asyncio.to_thread(visible_effect, last_input, fresh)
                    check()
                    await send(writer, dict(stable=stable, effect=effect))
                    return
                outcome = "result_changed"
                continue
            if serial == limit:
                raise RuntimeError("Observation expired")
            if not isinstance(op, str):
                raise ValueError("Invalid operation")
            if op == "wait":
                await asyncio.sleep(.65)
                outcome = "waited"
                continue
            point = pixel = keys = end = end_pixel = None
            if op in POINTER:
                fields = ("x", "y", "endX", "endY") if op == "drag" else ("x", "y")
                coords = [msg.get(k) for k in fields]
                if any(type(n) is not int or not 0 <= n <= 1000 for n in coords):
                    raise ValueError("Invalid point")
                def project(pair, size):
                    return [round(n * (v - 1) / 1000) for n, v in zip(pair, size)]

                size = source.size
                point = project(coords, size)
                pixel = project(coords, (width, height))
                if op == "drag":
                    end = project(coords[2:], size)
                    end_pixel = project(coords[2:], (width, height))
            else:
                keys = sequence(op, msg.get("value"))
                if not target:
                    raise RuntimeError("Cannot verify keyboard focus")
            async with host.focus_lock:
                fresh = await capture()
                different = op != "move" and await asyncio.to_thread(changed, frame, fresh, pixel)
                if end and not different:
                    different = await asyncio.to_thread(changed, frame, fresh, end_pixel)
                if point and size != source.size:
                    different = True
                if await focus() != target:
                    raise RuntimeError("Focus changed. Stopped before input.")
                check()
                if different:
                    if not rounds:
                        raise RuntimeError("Screen changed. Stopped before input.")
                    outcome = "skipped_stale"
                    continue
                last_input = fresh
                if end:
                    path = [[round(a + (b - a) * i / 16) for a, b in zip(point, end)] for i in range(17)]
                    await source.drag(path, check, target)
                elif scoped:
                    await source.apply(target, op, point, msg.get("value"))
                elif keys and isinstance(source, XScreen):
                    await source.type_keys(keys, check)
                elif keys and len(keys) > 1:
                    await portal_text(source, keys, target[0], check)
                elif keys:
                    await source.stroke(keys[0])
                else:
                    await source.input(op, point)
            if op == "move":
                await send(writer, {"moved": True})
                return
            ready = await settle(capture, fresh, check)
            outcome = "unchanged" if ready == fresh else "screen_updated"
            if scoped:
                ready = None
