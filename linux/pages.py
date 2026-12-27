"""Resolve a browser selection against the live desktop."""
import asyncio
import re
from urllib.parse import urlsplit

import tabs
from desktop import Desktop
from windows import windows


async def request(desktop, op, allowed, key=""):
    frames = await desktop.execute({"op": op, "id": key, "serial": 1}, allowed)
    if frames[0]["page"] in ("denied", "error") or frames[0]["note"].startswith("Partial"):
        raise ValueError("Browser list changed or incomplete")
    return [row for frame in frames for row in frame["rows"]]


async def inventory(host, allowed, strict=False):
    desktop = Desktop(host.keyboard, host.focus_lock)
    result = {}
    for key, _, label in await request(desktop, "browsers", allowed):
        try:
            rows = await request(desktop, "openTabs", allowed, key)
            if not rows:
                raise ValueError("Browser tabs unavailable")
        except (OSError, ValueError):
            if strict or not allowed():
                raise
            continue
        for token, title, _ in rows:
            result[token] = (title, label, desktop.targets["tabs"][token])
    return result


async def caption(target):
    uid, app, _ = target
    for name, kind, wid, active in await windows():
        if active and wid == uid and kind == app and name and not tabs.PRIVATE.search(name):
            return name
    raise ValueError("Browser focus changed")


async def resolve(host, target, allowed):
    desktop = Desktop(host.keyboard, host.focus_lock)
    desktop.targets["tabs"]["selected"] = target
    await request(desktop, "activate", allowed, "selected")
    title = await caption(target)
    address = await tabs.query(title, "url", allowed)
    if not address or not allowed() or await caption(target) != title:
        raise ValueError("Cannot verify page URL. Check browser accessibility.")
    return title, address


async def close_site(host, site, allowed):
    domain = urlsplit(site).hostname.removeprefix("www.")
    brand = {"mail.google.com": "gmail", "open.spotify.com": "spotify",
             "web.whatsapp.com": "whatsapp"}.get(domain, domain.split(".")[0])
    pages = await inventory(host, allowed, strict=True)
    matches = [target for title, _, target in pages.values()
               if re.search(r"\b" + re.escape(brand) + r"\b", title, re.I)]
    if not matches:
        return "No matching regular tab title"
    if len(matches) != 1:
        raise ValueError("Multiple matching tabs. Nothing closed")
    target = matches[0]
    title, address = await resolve(host, target, allowed)
    url = urlsplit(address)
    if url.scheme not in ("http", "https") or url.hostname not in {domain, "www." + domain, "m." + domain}:
        raise ValueError("Site does not match. Nothing closed")
    async with host.focus_lock:
        await asyncio.to_thread(host.keyboard.open)
        if (await caption(target) != title or await tabs.query(title, "url", allowed) != address
                or await caption(target) != title or not allowed()):
            raise ValueError("Page changed. Nothing closed")
        await asyncio.to_thread(host.keyboard.press, "W", 1, allowed)
        for _ in range(10):
            await asyncio.sleep(.1)
            rows = await windows()
            if not any(uid == target[0] and kind == target[1] and name == title
                       for name, kind, uid, _ in rows):
                return "Close requested and page changed"
    raise ValueError("Could not confirm tab change. No retry")
