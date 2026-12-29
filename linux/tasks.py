"""Check and run tasks for each phone."""
import asyncio
import json
import os
import re
import secrets
import subprocess
import time
from urllib.parse import quote_plus

import agent as tools
import events
import app_actions
import browse
import continuity
import desktop_actions
import observations
import pages
import private_tab
import radios
import workflow
from controls import POWER
from desktop import Desktop
from launcher import installed, launch
from media import COMMANDS
from monitor import Monitor

RADIOS = {"wifi_on", "wifi_off", "wifi_switch", "bluetooth_on", "bluetooth_off", "bluetooth_connect"}
APPS = set(desktop_actions.INPUTS) | {"app_action", "private_window", "ensure_app", "open_link", "close_site", "key", "browse", "site", "shortcut", "launch", "focus", "web_search", "youtube_search", "youtube_check", "youtube_if_open", "tab"}
TEXT = {"clipboard_sync", "wifi_switch", "bluetooth_connect"} | (APPS - {"youtube_check"})
LEVELS = tools.LEVELS
ACTIONS = {"clipboard_sync"} | tools.ACTIONS | RADIOS | APPS | LEVELS | set(POWER) | set(COMMANDS) | {"mute", "system_status", "now_playing"}


def plan(msg):
    action, value, delay = msg.get("action"), msg.get("value", ""), msg.get("delay", 0)
    if not isinstance(action, str) or action not in ACTIONS | {"workflow"}:
        raise ValueError("Unsupported action")
    if type(delay) is not int or not 0 <= delay <= 604800:
        raise ValueError("Choose a delay from zero to seven days.")
    if action == "workflow":
        workflow.steps(value, plan)
        return action, value, delay
    if not isinstance(value, str) or len(value) > 160 or any(ord(c) < 32 for c in value):
        raise ValueError("Invalid target")
    value = value.strip()
    if action == "key" and value not in events.KEYS:
        raise ValueError("Unsupported navigation key")
    if action in desktop_actions.INPUTS:
        desktop_actions.validate(action, value)
    if action == "private_window" and value not in private_tab.CONTROLS:
        raise ValueError("Unknown private window control")
    if action == "clipboard_sync" and value not in ("on", "off"):
        raise ValueError("Choose on or off")
    if action == "app_action" and not re.fullmatch(r"[^|]{1,80}[|][A-Za-z0-9_.-]{1,48}", value):
        raise ValueError("Choose a named app and one advertised action")
    if action == "open_link":
        continuity.link(value)
    if action == "browse":
        browse.parse(value)
    if action == "close_site" and value == "shorts":
        raise ValueError("Cannot identify Shorts by domain alone")
    if action in ("site", "close_site") and value not in workflow.SITES:
        raise ValueError("Unsupported site")
    if action == "shortcut" and value not in workflow.SHORTCUTS:
        raise ValueError("Unsupported browser shortcut")
    if action == "speed":
        if not re.fullmatch(r"[0-4](?:[.][0-9]{1,3})?", value) or not .25 <= float(value) <= 4:
            raise ValueError("Use a speed between 0.25 and 4")
    elif action == "match_level":
        if not re.fullmatch(r"(volume|brightness)[|](volume|brightness|battery)", value):
            raise ValueError("Check the level names")
    elif action in ("wait", "seek_seconds"):
        if not re.fullmatch("[0-9]{1,5}", value) or not (1 <= int(value) <= 300 if action == "wait" else int(value) <= 86400):
            raise ValueError("Check the number of seconds")
    elif action in tools.DELTAS:
        if not re.fullmatch(r"[+-]?(100|[1-9][0-9]?)", value):
            raise ValueError("Use a change of 1 to 100 percentage points")
    elif action == "seek_percent":
        if not re.fullmatch(r"[1-9]?[0-9]", value):
            raise ValueError("Seek from 0 to 99 percent")
    elif action in LEVELS:
        if not re.fullmatch(r"[0-9]{1,3}", value) or not (int(action == "brightness") <= int(value) <= 100):
            raise ValueError("Invalid percentage")
    elif bool(value) != (action in TEXT):
        raise ValueError("Check the action and its target.")
    return action, value, delay


class MissingTarget(ValueError):
    pass


def choose(rows, name):
    exact = [r for r in rows if r[1].casefold() == name.casefold()]
    found = exact or [r for r in rows if name.casefold() in r[1].casefold()]
    if not found:
        raise MissingTarget("No unique match. Target not found.")
    if len(found) != 1:
        raise ValueError("No unique match. Check the app, tab or window name.")
    return found[0][0]


async def browser(host, action, value, allowed):
    desktop = Desktop(host.keyboard, host.focus_lock)

    async def request(op, key=""):
        frames = await desktop.execute({"op": op, "id": key, "serial": 1}, allowed)
        if frames[0]["page"] in ("denied", "error"):
            raise ValueError(frames[0]["note"])
        return [row for frame in frames for row in frame["rows"]]

    if action == "focus":
        rows = await request("windows")
        # Some players show only the song title.
        apps = [row for row in rows if workflow.matches(row[2].removesuffix(" · Active"), value)]
        key = apps[0][0] if len(apps) == 1 else choose(rows, value)
        uid, app = desktop.targets["windows"][key]
        allowed()
        await request("focus", key)
        for _ in range(8):
            allowed()
            if any(front and wid == uid and kind == app for _, kind, wid, front in await workflow.windows()):
                return "Window selected"
            await asyncio.sleep(.1)
        raise ValueError("Could not verify window focus")
    if action in ("tab", "youtube_check", "youtube_if_open"):
        found = False
        incomplete = False
        for key, _, _ in await request("browsers"):
            try:
                rows = await request("openTabs", key)
            except (ValueError, OSError, subprocess.SubprocessError):
                allowed()
                incomplete = True
                continue
            if action == "tab":
                if any(value.casefold() in r[1].casefold() for r in rows):
                    await request("activate", choose(rows, value))
                    return "Tab selected"
            elif any(re.search(r"\bYouTube\b", r[1], re.I) for r in rows):
                found = True
                break
        if not found:
            if action == "youtube_check":
                return "No YouTube title found in readable tabs"
            if action == "youtube_if_open" and not incomplete:
                return "YouTube not found. Search skipped."
            raise ValueError("No matching readable tab. Search skipped.")
        if action == "youtube_check":
            return "YouTube found in a tab title"
    if not allowed():
        raise ValueError("Apps access disabled")
    base = ("https://www.google.com/search?q=" if action == "web_search"
            else "https://www.youtube.com/results?search_query=")
    recovery = await asyncio.to_thread(open_default, base + quote_plus(value), allowed)
    return "Search sent to default browser" + recovery


def open_default(url, allowed):
    options = dict(check=True, timeout=10, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    allowed()
    try:
        subprocess.run(["xdg-open", url], **options)
        return ""
    except FileNotFoundError as error:
        if error.filename != "xdg-open":
            raise
    allowed()
    subprocess.run(["gio", "open", url], **options)
    return " via GIO"


def open_site(value, allowed):
    return open_default(workflow.SITES[value], allowed)


class PlanStopped(Exception):
    pass


class Tasks:
    def __init__(self, host, folder):
        self.host = host
        self.path = folder / "tasks.json"
        self.jobs = json.loads(self.path.read_text()) if self.path.exists() else []
        self.timers = {}
        self.radio_lock = asyncio.Lock()
        self.private_tabs = private_tab.Sessions()
        for job in self.jobs:
            if job["state"] in ("running", "pending"):
                self.finish(job, "failed", "Linux host stopped before completion")

    @staticmethod
    def record(job):
        if not job.get("private"):
            return job
        reason = ""
        if job["state"] == "failed":
            reason = "Private task failed. Check browser and permissions."
            for marker, message in (
                    (private_tab.UNCONFIRMED, private_tab.UNCONFIRMED),
                    (private_tab.START_FAILED, private_tab.START_FAILED),
                    ("Multiple matching tabs", "Multiple matching tabs. Choose one before retrying."),
                    ("Cannot verify page URL", "Cannot verify page URL. Check browser accessibility."),
                    ("Site does not match", "Site does not match. Nothing closed."),
                    ("Could not find", "Could not find the requested browser."),
                    ("Browser list changed", "Browser list changed or incomplete. Refresh and retry."),
                    ("Could not confirm tab change", "Could not confirm tab change. Check the browser.")):
                if marker in job.get("reason", ""):
                    reason = message
                    break
        if job["state"] == "completed" and job.get("reason") in {
                "Verified window state: " + state for state in private_tab.WINDOW_STATES.values()}:
            reason = job["reason"]
        if private_tab.LOST in job.get("reason", ""):
            reason = private_tab.LOST
        record = dict(job, action="private", value="", text="Private browser task", reason=reason)
        if reason == private_tab.LOST:
            record["missing"] = "private"
        record.pop("thread", None)
        record.pop("resume", None)
        return record

    def save(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps([self.record(job) for job in self.jobs]))
        os.replace(tmp, self.path)

    def check(self, owner, action, agent):
        h = self.host
        if owner not in h.devices:
            raise ValueError("Phone unpaired")
        if agent and owner not in h.agents:
            raise ValueError("Enable Agent on Linux")
        if action in RADIOS and owner not in h.network:
            raise ValueError("Enable Connections on Linux")
        if action in POWER and owner not in h.power:
            raise ValueError("Enable Power controls on Linux")
        if action == "clipboard_sync" and owner not in getattr(h, "sharing", ()):
            raise ValueError("Enable Clipboard on Linux")
        if action in APPS and owner not in h.apps:
            raise ValueError("Enable Apps & keyboard on Linux")

    def history(self, owner):
        return [{k: v for k, v in self.record(j).items() if k != "owner"} for j in self.jobs if j["owner"] == owner]

    async def capabilities(self, owner, dynamic=True):
        self.check(owner, "system_status", True)
        players, battery = await asyncio.gather(
            self.host.media.mpris.discover(), asyncio.to_thread(events.battery_status))
        readings = await tools.read_controls(self.host) if dynamic else {}
        self.check(owner, "system_status", True)
        playing = [p for p in players if p.status == "Playing"]
        paused = [p for p in players if p.status == "Paused"]
        timeline = playing[0].timeline() if len(playing) == 1 else {}
        if battery is not None:
            readings.update(battery=round(battery.percent), plugged=battery.power_plugged)
        readings.update(playing=len(playing), paused=len(paused))
        if dynamic:
            stats = await asyncio.to_thread(Monitor().sample)
            readings.update({k: stats[k] for k in ("ram", "disk") if k in stats})
            active = playing or paused
            if len(active) == 1:
                readings.update(active[0].speed())
                readings.pop("speedId", None)
                now = active[0].timeline()
                for field in ("positionMs", "durationMs", "canSeek"):
                    if field in now:
                        readings[field] = now[field]
            self.check(owner, "system_status", True)
        actions = []
        for action in sorted(ACTIONS if dynamic else ACTIONS - tools.ACTIONS):
            if action == "private_window":
                continue
            try:
                self.check(owner, action, True)
            except ValueError:
                continue
            actions.append(action)
        catalog = dict(actions=actions, keys=events.KEYS if "key" in actions else [],
                       triggers=events.TRIGGERS, battery=battery is not None,
                       playing=len(playing), timeline=bool(timeline), trackId=timeline.get("trackId", ""))
        if dynamic:
            catalog.update(tools.describe(actions, workflow.SITES, workflow.SHORTCUTS, battery is not None))
            catalog["observations"] = observations.available(actions)
            catalog["readings"] = readings
        return catalog

    def check_step(self, owner, step):
        self.check(owner, step["action"], True)
        if step["when"] in tools.DESKTOP:
            self.check(owner, "tab", True)
        elif step["when"] in tools.NETWORK:
            self.check(owner, step["when"], True)

    def check_job(self, job):
        owner = job["owner"]
        self.check(owner, job["action"], job["agent"])
        if job["action"] == "workflow":
            for step in workflow.steps(job["value"], plan):
                self.check_step(owner, step)

    def submit(self, owner, msg, *, routine=None):
        action, value, delay = plan(msg)
        event = msg.get("trigger", "")
        events.validate(event)
        if event and delay:
            raise ValueError("Choose an event or a timer")
        agent = msg.get("op") != "radio"
        if action == "wait":
            raise ValueError("Use a timer or put wait between steps")
        if not agent and (action not in RADIOS or delay or event):
            raise ValueError("Invalid connection action")
        if msg.get("confirmed") is not True:
            raise ValueError("Confirm this action on your phone")
        self.check(owner, action, agent)
        private = action == "browse" and browse.parse(value)[1] == "private"
        steps = workflow.steps(value, plan) if action == "workflow" else [dict(action=action, value=value)]
        if action == "workflow":
            for step in steps:
                if step["action"] == "browse" and browse.parse(step["value"])[1] == "private":
                    private = True
                self.check_step(owner, step)
        if any(s["action"] == "private_window" for s in steps):
            if action != "private_window" or msg.get("resume") is not True or "thread" not in msg:
                raise ValueError("Use one private window action for this chat")
            private = True
        text = msg.get("text", "")
        if not isinstance(text, str) or len(text) > 480:
            raise ValueError("Shorten the task description")
        for step in steps:
            if step["action"] == "open_link" and step["value"] not in text.split():
                raise ValueError("Include the exact web link in your request")
        old = None
        if msg.get("op") == "edit":
            old = self.pending(owner, msg)
        elif sum(j["state"] == "pending" for j in self.history(owner)) >= 24:
            raise ValueError("Delete a pending task first")
        now = time.time()
        key = old["id"] if old else secrets.token_hex(10)
        job = dict(id=key, owner=owner, action=action, value=value, agent=agent, text=text,
                   created=old["created"] if old else now, due=now + delay, state="pending", reason="")
        if routine:
            job["routine"] = routine
        if event:
            job["trigger"] = event
        if event == "media_end" and "trackId" in msg:
            if not isinstance(msg["trackId"], str) or not re.fullmatch("[a-f0-9]{32}", msg["trackId"]):
                raise ValueError("Review the current media again")
            job["trackId"] = msg["trackId"]
        if "thread" in msg or "resume" in msg:
            thread = msg.get("thread")
            if (not isinstance(thread, str) or not re.fullmatch("[0-9a-f]{32}", thread)
                    or type(msg.get("resume")) is not bool or not private or delay or event
                    or sum(s["action"] in ("browse", "private_window") for s in steps) != 1):
                raise ValueError("Invalid private conversation")
            job.update(thread=thread, resume=msg["resume"])
        if private:
            job["private"] = True
        before = self.jobs
        past = [j for j in before if j["owner"] == owner and j["state"] in ("completed", "failed", "cancelled")]
        self.jobs = [job] + [j for j in before if j is not old and j not in past[99:]]
        try:
            self.save()
        except OSError:
            self.jobs = before
            raise
        if old:
            self.timers[key].cancel()
        self.timers[key] = asyncio.create_task(self.run(job))
        return "Task updated" if old else "Task added"

    def pending(self, owner, msg):
        for job in self.jobs:
            if job["owner"] == owner and job["id"] == msg.get("id") and job["state"] == "pending":
                return job
        raise ValueError("Task no longer pending")

    def delete(self, owner, msg):
        job = self.pending(owner, msg)
        self.timers.pop(job["id"]).cancel()
        self.jobs.remove(job)
        self.save()

    def cancel(self, owner, msg):
        for job in self.jobs:
            if job["owner"] == owner and job["id"] == msg.get("id") and job["state"] == "running":
                if job["action"] != "workflow":
                    break
                job["stopping"] = True
                return
        raise ValueError("No running plan to stop")

    def revoke(self, owner):
        self.private_tabs.clear(owner)
        for job in self.jobs[:]:
            if job["owner"] == owner:
                task = self.timers.pop(job["id"], None)
                if task:
                    task.cancel()
                self.jobs.remove(job)
        self.save()

    def close(self):
        self.private_tabs.clear()
        for task in self.timers.values():
            task.cancel()
        self.timers.clear()
        for job in self.jobs:
            if job["state"] in ("pending", "running"):
                self.finish(job, "failed", "Linux host closed before completion")

    def finish(self, job, state, reason):
        if state in ("failed", "cancelled") and job.get("reason"):
            reason = reason + " " + job["reason"]
        job.pop("progress", None)
        job.pop("stopping", None)
        job.update(state=state, ended=time.time(), reason=reason[:1400])
        if job.get("private"):
            job.update(self.record(job))
        self.save()

    async def run(self, job):
        try:
            steps = workflow.steps(job["value"], plan) if job["action"] == "workflow" else []
            key_task = job["action"] == "key" or any(s["action"] == "key" for s in steps)
            waits = any(s["action"] in ("wait", "wait_until") for s in steps)
            anchor = None
            if key_task and (waits or job.get("trigger") or job["due"] > job["created"]):
                anchor = await events.active_window()
            if job.get("trigger"):
                try:
                    async with asyncio.timeout(86400):
                        await events.wait(self.host, job["trigger"], lambda: self.check_job(job), job.get("trackId"))
                except TimeoutError:
                    raise ValueError("Event was not confirmed within 24 hours") from None
            else:
                while (left := job["due"] - time.time()) > 0:
                    await asyncio.sleep(min(left, 2))
                if time.time() - job["due"] > 60:
                    raise ValueError("Missed scheduled time while laptop was asleep")
            self.check_job(job)
            job["state"] = "running"
            if not job.get("private"):
                job["progress"] = "Running " + job["action"].replace("_", " ")
            self.save()
            budget = 90
            if job["action"] == "workflow":
                for step in workflow.steps(job["value"], plan):
                    if step["action"] == "wait":
                        budget += int(step["value"])
                    elif step["action"] == "wait_until":
                        budget += 60
            result = await asyncio.wait_for(self.execute({**job, "_anchor": anchor, "_live": job}), budget)
            self.finish(job, "completed", result)
        except MissingTarget as error:
            if job["action"] in ("focus", "launch") and not job.get("trigger") and job["created"] == job["due"]:
                job["missing"] = "window" if job["action"] == "focus" else "app"
            self.finish(job, "failed", str(error))
        except PlanStopped:
            self.finish(job, "cancelled", "Stopped. Earlier actions may have run.")
        except ValueError as error:
            self.finish(job, "failed", str(error) or "Invalid action")
        except (TimeoutError, subprocess.TimeoutExpired):
            self.finish(job, "failed", "Timed out. Check the laptop before retrying.")
        except (OSError, subprocess.CalledProcessError) as error:
            self.finish(job, "failed", f"Linux command failed ({type(error).__name__}). Check permissions and dependencies.")
        except Exception as error:
            self.finish(job, "failed", f"Could not complete action ({type(error).__name__})")
        finally:
            if self.timers.get(job["id"]) is asyncio.current_task():
                del self.timers[job["id"]]

    async def execute(self, job):
        h = self.host
        owner, action, value = job["owner"], job["action"], job["value"]

        live = job.get("_live", job)

        def allowed():
            if live.get("stopping"):
                raise PlanStopped
            self.check(owner, action, job["agent"])
            return True

        allowed()
        if action == "workflow":
            results = []

            steps = workflow.steps(value, plan)
            if any(step["action"] == "close_site" for step in steps):
                for step in steps:
                    if step["action"] == "browse" and step["when"] == "always":
                        await asyncio.to_thread(browse.command, step["value"])
            previous = None
            for index, step in enumerate(steps, 1):
                def can_inspect():
                    allowed()
                    self.check_step(owner, step)
                    return True

                can_inspect()
                name, match = step["when"], step["match"]
                live["progress"] = f"Step {index} of {len(steps)}"
                if not live.get("private"):
                    live["progress"] += " · " + step["action"].replace("_", " ")
                try:
                    if step["action"] == "check":
                        run = await workflow.applies(h, step, can_inspect)
                        result = f"{name.replace('_', ' ')} {match}".strip() + (" · yes" if run else " · no")
                        previous = None
                    elif step["action"] in ("require", "wait_until"):
                        # Scanning browser tabs can change focus. Do it once.
                        attempts = 1 if name.startswith("tab_") else 6
                        if step["action"] == "wait_until":
                            attempts = 120
                            live["progress"] += f" · Waiting for {name.replace('_', ' ')}"
                        for attempt in range(attempts):
                            can_inspect()
                            if await workflow.applies(h, step, can_inspect):
                                break
                            if attempt == attempts - 1:
                                raise ValueError("Condition was not met")
                            await asyncio.sleep(.5)
                        result = "Condition verified"
                        previous = None
                    else:
                        if previous and previous[:2] == (name, match.casefold()):
                            run = not previous[2]
                            previous = None
                        else:
                            run = await workflow.applies(h, step, can_inspect)
                            previous = (tools.OPPOSITE.get(name), match.casefold(), run)
                        can_inspect()
                        if run:
                            result = await self.execute({**job, "action": step["action"], "value": step["value"]})
                        elif name in tools.DESKTOP:
                            state = "already open" if name.endswith("_missing") else "not open"
                            result = f"Skipped · {match[:60]} {state}"
                        else:
                            result = "Skipped · condition false"
                except (OSError, ValueError, subprocess.SubprocessError) as error:
                    reason = str(error) if isinstance(error, ValueError) else "Desktop command failed"
                    raise ValueError(f"Step {index} failed. {reason}. Earlier steps may have run.") from error
                results.append(f"{index}. {result[:130]}")
                if not live.get("private"):
                    live["reason"] = " / ".join(results)
            return " / ".join(results)
        if action == "wait":
            for remaining in range(int(value), 0, -1):
                allowed()
                live["progress"] = f"Waiting · {remaining} s left"
                await asyncio.sleep(1)
            allowed()
            return f"Waited {value} s"
        if action == "open_link":
            return await asyncio.to_thread(browse.start, ["xdg-open", continuity.link(value)], allowed)
        if action == "ensure_app":
            condition = dict(when="app_open", match=value)
            if not await workflow.applies(h, condition, allowed):
                await self.execute({**job, "action": "launch"})
                for _ in range(20):
                    await asyncio.sleep(.25)
                    if await workflow.applies(h, condition, allowed):
                        break
                else:
                    raise ValueError("Launch requested but window did not appear")
            allowed()
            if any(front and workflow.matches(app, value)
                   for _, app, _, front in await workflow.windows()):
                return "Verified app already focused"
            return await browser(h, "focus", value, allowed)
        if action == "private_window":
            return await self.private_tabs.control(owner, job["thread"], value, allowed)
        if action in desktop_actions.INPUTS:
            return await desktop_actions.execute(h, action, value, allowed)
        if action == "clipboard_sync":
            h.set_sync(owner, value == "on")
            if (owner in h.syncing) != (value == "on"):
                raise ValueError("Could not verify clipboard sync")
            return "Clipboard sync " + value
        if action == "key":
            async with h.focus_lock:
                await asyncio.to_thread(h.keyboard.open)
                if job.get("_anchor") and await events.active_window() != job["_anchor"]:
                    raise ValueError("Active window changed. Key was not sent.")
                allowed()
                await asyncio.to_thread(h.keyboard.press, value, 0, allowed)
            return "Pressed " + value
        if action == "close_site":
            return await pages.close_site(h, workflow.SITES[value], allowed)
        if action == "browse":
            if job.get("thread"):
                return await self.private_tabs.visit(owner, job["thread"], value, job["resume"], allowed)
            return await pages.visit(value, allowed)
        if action == "site":
            recovery = await asyncio.to_thread(open_site, value, allowed)
            return "Sent " + value + " to browser" + recovery
        if action == "shortcut":
            return await workflow.shortcut(h, value, allowed)
        if action == "system_status":
            monitor = Monitor()
            await asyncio.to_thread(monitor.sample)
            await asyncio.sleep(.3)
            data = await asyncio.to_thread(monitor.sample)
            return " · ".join(f"{label} {data[key]}%" for key, label in
                              [("battery", "Battery"), ("cpu", "CPU"), ("ram", "RAM"), ("disk", "Disk")]
                              if key in data) or "Status unavailable"
        if action in RADIOS:
            async with self.radio_lock:
                allowed()
                return await asyncio.to_thread(radios.change, action, value)
        if action == "app_action":
            name, control = value.split("|")
            row = app_actions.resolve(await asyncio.to_thread(installed), name)
            if not row:
                raise ValueError("Choose one installed app by exact name")
            allowed()
            await asyncio.to_thread(app_actions.controls, row[2], control, allowed)
            return f"Requested {control} in {row[0]}"
        if action == "launch":
            rows = await asyncio.to_thread(installed)
            recovery = ""
            try:
                app = choose([(path, name) for name, _, path in rows], value)
            except MissingTarget:
                row = app_actions.resolve(rows, value)
                if not row:
                    raise
                app = row[2]
                recovery = " via exact desktop ID"
            allowed()
            try:
                await asyncio.to_thread(launch, app)
            except FileNotFoundError as error:
                if error.filename != "gio":
                    raise
                live["progress"] = "Launcher missing · using desktop API"
                allowed()
                await asyncio.to_thread(app_actions.controls, app, "", allowed)
                recovery += " via desktop API"
            return "Launch requested" + recovery
        if action in APPS:
            return await browser(h, action, value, allowed)
        async with h.lock:
            allowed()
            if action == "match_level":
                field, source = value.split("|")
                state = (await asyncio.to_thread(Monitor().sample) if source == "battery"
                         else await tools.read_controls(h))
                if source not in state:
                    raise ValueError(f"Cannot read {source}")
                return await tools.adjust(h, field, str(min(100, max(int(field == "brightness"), state[source]))), allowed)
            if action in tools.MEDIA:
                return await tools.playback(h, action, value, allowed)
            if action in LEVELS | tools.DELTAS | {"mute_on", "mute_off"}:
                return await tools.adjust(h, action, value, allowed)
            if action == "now_playing":
                info = await h.media.handle({"key": "info"})
                return " · ".join(part for part in (info.get("title"), info.get("artist"), info.get("status"))
                                  if part) or "No player information"
            if action in COMMANDS:
                result = await h.media.handle({"key": action})
                if result.get("note", "").startswith("Seek key sent"):
                    return result["note"]
                if result.get("note") or result.get("type") == "error":
                    raise ValueError(result.get("note") or "Media command unavailable")
                return "Media command sent"
            msg = {"type": action, "confirmed": True}
            await asyncio.to_thread(h.controls.apply, msg)
            return "Linux accepted the command"
