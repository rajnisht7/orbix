"""Check every step before running the plan."""
import asyncio
import json
import re
import subprocess

import agent
from desktop import Desktop, BROWSER
from tabs import PRIVATE
from windows import windows

SITES = {
    "shorts": "https://www.youtube.com/shorts",
    "youtube": "https://www.youtube.com/",
    "github": "https://github.com/",
    "gmail": "https://mail.google.com/",
    "google": "https://www.google.com/",
    "reddit": "https://www.reddit.com/",
    "wikipedia": "https://www.wikipedia.org/",
    "spotify": "https://open.spotify.com/",
    "whatsapp": "https://web.whatsapp.com/",
    "netflix": "https://www.netflix.com/",
    "linkedin": "https://www.linkedin.com/",
}
SHORTCUTS = {
    "new_tab": ("T", 1), "next_tab": ("PAGEDOWN", 1),
    "previous_tab": ("PAGEUP", 1), "reload": ("R", 1),
    "reopen_tab": ("T", 5), "back": ("LEFT", 2), "forward": ("RIGHT", 2),
}
GUARDS = {"always"} | agent.DESKTOP | agent.LEVEL_CHECKS | agent.FLAGS | agent.NETWORK


def steps(value, validate):
    if not isinstance(value, str) or len(value.encode("utf-8")) > 3200:
        raise ValueError("Plan too large")
    items = json.loads(value)
    if not isinstance(items, list) or not 1 <= len(items) <= 10:
        raise ValueError("Choose one to ten steps")
    for index, step in enumerate(items):
        if not isinstance(step, dict) or set(step) != {"action", "value", "when", "match"}:
            raise ValueError("Malformed step")
        if step["action"] == "workflow":
            raise ValueError("Nested plans are unsupported")
        if step["action"] in ("check", "require", "wait_until"):
            if step["value"] != "" or step["when"] == "always":
                raise ValueError("Choose a condition to check")
            action, target = step["action"], ""
        else:
            action, target, _ = validate(step)
        step["value"] = target
        condition, name = step["when"], step["match"]
        if (not isinstance(condition, str) or condition not in GUARDS or not isinstance(name, str)
                or len(name) > 80 or (name and not name.isprintable())
                or (condition in agent.DESKTOP | agent.LEVEL_CHECKS) != bool(name.strip())
                or (condition in agent.LEVEL_CHECKS and not re.fullmatch(r"100|[1-9]?[0-9]", name.strip()))):
            raise ValueError("Invalid condition")
        if action == "wait_until" and condition.startswith("tab_"):
            raise ValueError("Use require for a one-time browser check")
        if action == "wait" and index == len(items) - 1:
            raise ValueError("Add an action after waiting")
        step["match"] = name.strip()
        if index < len(items) - 1 and action in ("shutdown", "restart", "suspend", "lock"):
            raise ValueError("Power actions must be last")
    return items


def matches(title, name):
    return re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", title, re.I) is not None


async def tab_exists(host, name, allowed):
    desktop = Desktop(host.keyboard, host.focus_lock)
    frames = await desktop.execute({"op": "browsers", "serial": 1}, allowed)
    if any(f["page"] != "browsers" for f in frames):
        raise ValueError("Browser list unavailable")
    candidates = [row for f in frames for row in f["rows"]]
    if any(matches(title, name) and title != detail.split(" · ")[0] for _, title, detail in candidates):
        return True
    incomplete = False
    for key, _, _ in candidates:
        allowed()
        try:
            frames = await desktop.execute({"op": "openTabs", "serial": 1, "id": key}, allowed)
        except (OSError, subprocess.SubprocessError, TimeoutError, ValueError):
            incomplete = True
            continue
        rows = [row for f in frames for row in f.get("rows", [])]
        if any(matches(row[1], name) for row in rows):
            return True
        if not rows or any(f["page"] != "tabs" or f.get("note", "").startswith("Partial list") for f in frames):
            incomplete = True
    if incomplete:
        raise ValueError("Some tabs were unreadable. Check Apps access and browser shortcuts.")
    return False


async def applies(host, step, allowed):
    condition, name = step["when"], step["match"]
    if condition == "always":
        return True
    allowed()
    if condition not in agent.DESKTOP:
        result = await agent.condition(host, condition, name)
        allowed()
        return result
    if condition.startswith("tab_"):
        found = await tab_exists(host, name, allowed)
    else:
        found = any(matches(app, name) or matches(title, name) for title, app, _, _ in await windows())
    allowed()
    return found == condition.endswith("_open")


async def shortcut(host, name, allowed):
    async with host.focus_lock:
        active = next(((title, app, uid) for title, app, uid, front in await windows() if front), None)
        if not active or not BROWSER.search(active[1]) or PRIVATE.search(active[0]):
            raise ValueError("A non-private browser window must be active")
        await asyncio.to_thread(host.keyboard.open)
        if not any(front and (title, app, uid) == active for title, app, uid, front in await windows()):
            raise ValueError("Browser focus changed")
        key, mods = SHORTCUTS[name]
        await asyncio.to_thread(host.keyboard.press, key, mods, allowed)
        return "Sent " + name.replace("_", " ")
