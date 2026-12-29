"""Read desktop facts without changing focus or exposing titles."""
import asyncio
import subprocess

import browse
import app_actions
import radios
import tabs
from desktop import BROWSER
from launcher import installed
from windows import windows
from workflow import matches


ACCESS = {"app": "launch", "browser": "browse", "tab": "tab",
          "wifi": "wifi_on", "bluetooth": "bluetooth_on"}


def available(actions):
    return [name for name, action in ACCESS.items() if action in actions]


async def tab_status(target, allowed):
    rows = [(title, active) for title, app, _, active in await windows()
            if BROWSER.search(app) and title and not tabs.PRIVATE.search(title)]
    for title, active in rows:
        if matches(title, target):
            return {"found": True, "focused": bool(active)}
    incomplete = False
    for title, active in rows:
        if not active or sum(name == title for name, _ in rows) != 1:
            incomplete = True
            continue
        allowed()
        entries = await tabs.query(title, None, allowed)
        if not entries:
            incomplete = True
        if any(matches(entry[0], target) for entry in entries):
            return {"found": True, "focused": False}
    return {"unknown": True} if incomplete else {"found": False}


async def inspect(tool, target, allowed):
    if tool == "tab":
        return await tab_status(target, allowed)
    if tool in ("wifi", "bluetooth"):
        enabled, devices = await asyncio.to_thread(radios.wifi if tool == "wifi" else radios.bluetooth)
        result = {"enabled": enabled}
        if target:
            choices = [active for _, name, active in devices if name.casefold() == target.casefold()]
            result.update(known=bool(choices), connected=any(choices), ambiguous=len(choices) > 1)
        return result
    if tool == "browser":
        try:
            await asyncio.to_thread(browse.destination, target.lower(), "normal", "about:blank")
        except ValueError:
            return {"installed": False}
        return {"installed": True}
    names = await asyncio.to_thread(installed)
    choices = [name for name, _, _ in names if target.casefold() in name.casefold()]
    exact = [name for name in choices if name.casefold() == target.casefold()]
    result = {"installed": bool(choices), "ambiguous": len(exact or choices) > 1}
    row = app_actions.resolve(names, target)
    if row:
        result.update(installed=True, ambiguous=False)
        try:
            controls = await asyncio.to_thread(app_actions.controls, row[2])
            if controls:
                result["controls"] = controls
        except (OSError, ValueError, AttributeError, TypeError):
            pass
    allowed()
    try:
        rows = await windows()
    except (OSError, ValueError, subprocess.SubprocessError):
        return dict(result, unknown=True)
    active = [front for title, app, _, front in rows if not tabs.PRIVATE.search(title)
              and matches(app, target)]
    return dict(result, running=bool(active), focused=any(active))


async def observe(tasks, owner, tool, target, writer):
    if (not isinstance(tool, str) or tool not in ACCESS or not isinstance(target, str)
            or len(target) > 80 or not target.isprintable() or target != target.strip()
            or (not target and tool not in ("wifi", "bluetooth"))
            or (tool == "browser" and target.lower() not in browse.BROWSERS)):
        raise ValueError("Invalid observation")

    def allowed():
        tasks.check(owner, ACCESS[tool], True)
        if writer.is_closing():
            raise ValueError("Phone disconnected")
        return True

    allowed()
    try:
        result = await asyncio.wait_for(inspect(tool, target, allowed), 5)
    except (OSError, ValueError, subprocess.SubprocessError):
        result = {"unknown": True}
    allowed()
    return result
