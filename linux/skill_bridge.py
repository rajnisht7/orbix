"""Local access to Orbix for a user-enabled MCP session."""
import asyncio
import base64
import json
import os
import secrets
import tempfile
import time

import browse
import events
import mirror
import notifications
import observations
import private_tab
import workflow
from tasks import plan

# Newly added Android commands need an explicit review before external use.
ACTIONS = frozenset("""
volume brightness volume_by brightness_by match_level mute_on mute_off
play pause stop previous next forward back speed seek_seconds seek_percent
system_status now_playing launch ensure_app focus app_action site browse
web_search youtube_search tab shortcut lock suspend wifi_switch bluetooth_connect
wait require wait_until check
""".split())
CHECKS = {"check", "require", "wait_until"}


def words(value, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit or not value.isprintable():
        raise ValueError("Expected short printable text")
    return value.strip()


class Bridge:
    def __init__(self, host, folder):
        self.host = host
        self.path = folder / "skill-session.json"
        self.owner = self.listener = self.review = None
        self.writable = self.busy = self.starting = False
        self.connections = set()
        self.receipts = {}
        self.observation = None
        self.threads = set()
        self.secret = None

    async def start(self, owner, writable, review):
        if self.owner or self.starting:
            raise ValueError("Stop the existing MCP session first")
        self.host.tasks.check(owner, "system_status", True)
        self.starting = True
        try:
            self.listener = await asyncio.start_server(
                self.handle, "127.0.0.1", 0, ssl=self.host.context,
                ssl_handshake_timeout=4, limit=16384)
            self.host.tasks.check(owner, "system_status", True)
            self.secret = secrets.token_hex(32)
            endpoint = dict(port=self.listener.sockets[0].getsockname()[1],
                            pin=self.host.pin, secret=self.secret)
            with tempfile.NamedTemporaryFile("w", dir=self.path.parent, delete=False) as f:
                try:
                    json.dump(endpoint, f)
                    f.flush()
                    os.replace(f.name, self.path)
                except BaseException:
                    os.unlink(f.name)
                    raise
            self.owner, self.writable, self.review = owner, writable, review
        except BaseException:
            if self.listener:
                self.listener.close()
                self.listener = None
            self.secret = None
            raise
        finally:
            self.starting = False

    def stop(self):
        if not self.owner:
            return
        self.listener.close()
        self.listener = self.secret = None
        for connection in list(self.connections):
            connection.cancel()
        tasks = self.host.tasks
        for ticket in self.receipts.values():
            job = ticket.get("job")
            if (job and job["state"] in ("running", "pending")
                    and any(j is job for j in tasks.jobs)):
                job["stopping"] = True
                timer = tasks.timers.pop(job["id"], None)
                if timer:
                    timer.cancel()
                job.update(state="cancelled", reason="MCP stopped. Earlier steps may have run.",
                           ended=time.time())
                job.pop("progress", None)
        for thread in self.threads:
            tasks.private_tabs.clear(self.owner, thread)
        self.observation = None
        self.threads.clear()
        self.receipts.clear()
        self.owner = self.review = None
        self.writable = False
        try:
            self.path.unlink(missing_ok=True)
            tasks.save()
        except OSError:
            pass

    async def handle(self, reader, writer):
        current = asyncio.current_task()
        self.connections.add(current)
        try:
            if len(self.connections) > 12 or not self.owner:
                return
            req = json.loads(await asyncio.wait_for(reader.readline(), 5))
            if not isinstance(req, dict) or not secrets.compare_digest(
                    self.secret, words(req.pop("secret", ""), 64)):
                return
            async with asyncio.timeout(75):
                try:
                    reply = await self.dispatch(req, reader, writer)
                    self.check("browse" if "image" in reply else "system_status")
                except (ValueError, TypeError, KeyError) as exc:
                    reply = dict(error=str(exc)[:200] if isinstance(exc, ValueError) else "Invalid request")
                except Exception:
                    reply = dict(error="Operation unconfirmed. Check Orbix history before retrying.")
                writer.write(json.dumps(reply).encode() + b"\n")
                await writer.drain()
        except (ValueError, TypeError, OSError, RecursionError, TimeoutError):
            pass
        finally:
            self.connections.discard(current)
            writer.close()

    def check(self, action="system_status"):
        self.host.tasks.check(self.owner, action, True)

    def can_alert(self):
        bridge = self.host.notifications
        session = bridge.sessions.get(self.owner)
        return bool(self.owner in bridge.enabled and session and not session.writer.is_closing()
                    and session.writer.transport.get_write_buffer_size() <= 65536)

    async def discover(self):
        data = await self.host.tasks.capabilities(self.owner)
        data["tools"] = {a: v for a, v in data["tools"].items() if a in ACTIONS}
        data["tools"].update({a: "use when and match" for a in CHECKS})
        data["keys"] = []
        data["pageKeys"] = events.KEYS if self.writable and self.owner in self.host.apps else []
        if "browse" in data["tools"]:
            data["tools"]["private_window"] = private_tab.CONTROLS
            data["browsers"] = sorted(browse.BROWSERS)
        data["actions"] = sorted(data["tools"])
        if not self.writable:
            data["actions"] = []
            data["tools"] = {}
        data.update(profile=self.owner[:8], mode="review" if self.writable else "read-only",
                    phoneAlerts=self.writable and self.can_alert(),
                    screenshot=self.writable and self.owner in self.host.apps,
                    sites=sorted(workflow.SITES) if self.owner in self.host.apps else [])
        return data

    def validate(self, request):
        if "alert" in request:
            if not self.can_alert():
                raise ValueError("Enable notifications and connect the selected phone")
            title, body = words(request["alert"], 100), words(request["body"], 360)
            if notifications.sensitive(title, body):
                raise ValueError("Sensitive notification blocked")
            return dict(title=title, body=body)
        steps = request["steps"]
        if not isinstance(steps, list) or not 1 <= len(steps) <= 10:
            raise ValueError("Choose one to ten steps")
        for step in steps:
            if not isinstance(step, dict) or not all(isinstance(v, str) for v in step.values()):
                raise ValueError("Step fields must be strings")
            if step["action"] not in ACTIONS | {"private_window"}:
                raise ValueError("Action unavailable to external agents")
            if any(v and not v.isprintable() for v in step.values()):
                raise ValueError("Invalid control character")
        value = json.dumps(steps, separators=(",", ":"), ensure_ascii=False)
        normalized = workflow.steps(value, plan)
        delay, trigger = request.get("delay", 0), request.get("trigger", "")
        plan(dict(action="workflow", value=value, delay=delay))
        events.validate(trigger)
        if trigger and delay:
            raise ValueError("Choose a trigger or a delay")
        private = False
        for step in normalized:
            self.host.tasks.check_step(self.owner, step)
            op = step["action"]
            if op == "private_window" or op == "browse" and browse.parse(step["value"])[1] == "private":
                private = True
            if op == "wait" and len(steps) == 1:
                raise ValueError("Use delay instead")
        thread = request.get("private_session", "")
        if private:
            if len(steps) != 1 or trigger or delay or normalized[0]["when"] != "always":
                raise ValueError("Use one immediate step for a private page")
            if normalized[0]["action"] == "private_window" and not thread:
                raise ValueError("Select an existing private session")
            if thread and (thread not in self.threads or not self.host.tasks.private_tabs.available(self.owner, thread)):
                raise ValueError("Private session unavailable")
        elif thread:
            raise ValueError("Private sessions only accept private browsing commands")
        if trigger == "media_end":
            track = words(request.get("track_id"), 32)
            if len(track) != 32 or any(c not in "0123456789abcdef" for c in track):
                raise ValueError("Use the current trackId from discovery")
        elif request.get("track_id"):
            raise ValueError("track_id requires media_end")
        return dict(steps=normalized, delay=delay, trigger=trigger,
                    track_id=request.get("track_id", ""), private_session=thread, private=private)

    def prune(self):
        now = time.monotonic()
        for key, item in list(self.receipts.items()):
            if item.get("reviewing"):
                continue
            if item.get("job", {}).get("state") in ("pending", "running") and not self.replaced(item):
                continue
            if item["expires"] <= now:
                del self.receipts[key]
        if len(self.receipts) > 128:
            for key, item in list(self.receipts.items()):
                if item.get("job", {}).get("state") in ("completed", "cancelled", "failed"):
                    del self.receipts[key]
                    if len(self.receipts) <= 96:
                        break

    def replaced(self, item):
        job = item.get("job")
        return (job and job["state"] in ("pending", "running")
                and not any(j is job for j in self.host.tasks.jobs))

    def snapshot(self, item):
        if "job" not in item:
            return dict(state=item["state"])
        if self.replaced(item):
            return dict(state="unavailable", reason="Pending task changed outside MCP. Check History.")
        job = self.host.tasks.record(item["job"])
        data = {k: job[k] for k in ("id", "state", "progress", "reason", "ended") if k in job}
        if item.get("thread") and self.host.tasks.private_tabs.available(self.owner, item["thread"]):
            data["private_session"] = item["thread"]
        return data

    def submit(self, item, preview):
        if "title" in preview:
            self.host.notifications.sessions[self.owner].emit(
                op="post", id=notifications.token(), app="Orbix Agent",
                **preview, reply=False, actions={})
            item["state"] = "queued_to_phone"
            return
        steps = preview["steps"]
        msg = dict(action="workflow", value=json.dumps(steps, separators=(",", ":"), ensure_ascii=False),
                   delay=preview["delay"], trigger=preview["trigger"], confirmed=True,
                   text="MCP · " + ", ".join(s["action"] for s in steps))
        if preview["track_id"]:
            msg["trackId"] = preview["track_id"]
        if preview["private"]:
            existing = preview["private_session"]
            thread = existing or secrets.token_hex(16)
            item["thread"] = thread
            msg.update(steps[0], thread=thread, resume=bool(existing))
        self.host.tasks.submit(self.owner, msg)
        item["job"] = self.host.tasks.jobs[0]
        if "thread" in item:
            self.threads.add(item["thread"])

    async def dispatch(self, req, reader, writer):
        self.check()
        op = req["op"]
        if op == "discover":
            return await self.discover()
        if op == "observe":
            return await observations.observe(self.host.tasks, self.owner, req["kind"], req["target"], writer)
        if op == "routines":
            return dict(routines=[{k: r[k] for k in ("id", "name", "revision")}
                                  for r in self.host.routines.handle(self.owner, dict(op="routine_list"))])
        if not self.writable:
            raise ValueError("Read-only MCP session")
        self.prune()
        if op in ("page", "page_input"):
            return await self.page(req, reader)
        if op == "screenshot":
            return await self.picture(reader)
        if op in ("prepare", "notify", "routine"):
            if len(self.receipts) >= 256:
                raise ValueError("Too many proposals. Wait for them to expire.")
            request = self.request_for(req)
            preview = self.validate(request)
            key = secrets.token_hex(16)
            self.receipts[key] = dict(request=req, state="prepared", expires=time.monotonic() + 120)
            asyncio.get_running_loop().call_later(121, self.expire, key)
            return dict(ticket=key, preview=preview, expires_in=120)
        item = self.receipts.get(words(req["ticket"], 32))
        if not item:
            raise ValueError("Unknown or expired ticket. Check history before starting over.")
        if op == "result" or self.replaced(item):
            return self.snapshot(item)
        if op == "cancel":
            job = item.get("job")
            if not job:
                if item["state"] in ("prepared", "reviewing"):
                    item.update(state="cancelled", request=None)
            elif job["state"] == "pending":
                self.host.tasks.delete(self.owner, job)
                job.update(state="cancelled", reason="Removed before execution")
            elif job["state"] == "running":
                self.host.tasks.cancel(self.owner, job)
                return dict(state="stopping")
            return self.snapshot(item)
        if op != "run":
            raise ValueError("Unsupported operation")
        if item["state"] != "prepared":
            return self.snapshot(item)
        if self.busy:
            raise ValueError("Finish the open Linux review first")
        preview = self.validate(self.request_for(item["request"]))
        item.update(state="reviewing", reviewing=True)
        self.busy = True
        try:
            approved = await asyncio.wait_for(self.review(self.owner, preview), 45)
            if item["state"] == "cancelled":
                return self.snapshot(item)
            if not approved or time.monotonic() >= item["expires"] or reader.at_eof() or writer.is_closing():
                item["state"] = "denied"
            else:
                self.check()
                if preview != self.validate(self.request_for(item["request"])):
                    raise ValueError("Plan changed. Prepare a fresh request")
                self.submit(item, preview)
                item["expires"] = time.monotonic() + 3600
            return self.snapshot(item)
        finally:
            self.busy = False
            item.pop("reviewing", None)
            item.pop("request", None)
            if item["state"] == "reviewing":
                item["state"] = "submitted" if "job" in item else "aborted"

    def request_for(self, req):
        op = req["op"]
        if op == "notify":
            return dict(alert=req["title"], body=req["body"])
        if op == "routine":
            row = self.host.routines.rows.get(req["id"])
            if not row or row["owner"] != self.owner or row["revision"] != req["revision"]:
                raise ValueError("Routine changed or unavailable")
            steps = (json.loads(row["value"]) if row["action"] == "workflow" else
                     [dict(action=row["action"], value=row["value"], when="always", match="")])
            return dict(steps=steps, trigger=row["trigger"], delay=row["delay"], track_id=req.get("track_id", ""))
        return {k: req[k] for k in ("steps", "delay", "trigger", "track_id", "private_session") if k in req}

    async def picture(self, reader):
        self.check("browse")
        if self.busy:
            raise ValueError("Another review is open")
        self.busy = True
        try:
            if not await asyncio.wait_for(self.review(self.owner, dict(screenshot=True)), 40) or reader.at_eof():
                raise ValueError("Screen sharing denied")
            self.check("browse")
            source = mirror.screen(False)
            try:
                async with asyncio.timeout(28):
                    await source.start()
                    frame = await source.next_frame()
                    if not frame or len(frame) > 2**21:
                        raise ValueError("Screen unavailable")
                    self.check("browse")
                    image = base64.b64encode(frame).decode("ascii")
            finally:
                await source.close()
            self.check("browse")
            return dict(image=image)
        finally:
            self.busy = False

    async def page(self, req, reader):
        from tab_screen import TabScreen

        self.check("browse")
        if self.busy:
            raise ValueError("Finish the open Linux review first")
        action = req["op"] == "page_input"
        observation = self.observation
        if action:
            if (not observation or observation["id"] != req["observation"]
                    or observation["expires"] < time.monotonic()):
                raise ValueError("Get a fresh page image")
            thread = observation["thread"]
            op, x, y, value = req["action"], req["x"], req["y"], req["value"]
            if op not in ("tap", "up", "down", "move", "key", "type"):
                raise ValueError("Invalid page action")
            if any(type(n) is not int or not 0 <= n <= 1000 for n in (x, y)):
                raise ValueError("Use coordinates from 0 to 1000")
            if op == "key" and value not in events.KEYS:
                raise ValueError("Unsupported page key")
            if op == "type":
                words(value, 120)
            if op not in ("key", "type") and value:
                raise ValueError("Do not attach text to pointer input")
            summary = dict(page_input=op, x=x, y=y, value=value)
        else:
            thread = req["private_session"]
            summary = dict(private_page=True)
        if thread not in self.threads or not self.host.tasks.private_tabs.available(self.owner, thread):
            raise ValueError("Private page unavailable")
        self.observation = None
        self.busy = True
        try:
            if not await asyncio.wait_for(self.review(self.owner, summary), 40) or reader.at_eof():
                raise ValueError("Private page request denied")
            self.check("browse")
            source = TabScreen(self.host, self.owner, thread)
            try:
                async with asyncio.timeout(12):
                    await source.start()
                    target = await source.focus()
                    frame = await source.frame("frame", None)
                    if not frame or len(frame) > 2**21 or await source.focus() != target:
                        raise ValueError("Page changed or unavailable")
                    self.check("browse")
                    if action:
                        if (observation["target"] != target or observation["size"] != source.size
                                or observation["frame"] != frame or reader.at_eof()
                                or time.monotonic() > observation["expires"]):
                            raise ValueError("Page changed. No input sent.")
                        point = [round(n * (length - 1) / 1000) for n, length in zip((x, y), source.size)]
                        await source.apply(target, op, point, value)
                        return dict(state="sent", verified=False)
                    key = secrets.token_hex(16)
                    self.observation = dict(thread=thread, size=source.size, frame=frame,
                                            id=key, target=target, expires=time.monotonic() + 90)
                    asyncio.get_running_loop().call_later(90, self.forget, key)
                    return dict(image=base64.b64encode(frame).decode("ascii"), observation=key)
            finally:
                await source.close()
        finally:
            self.busy = False

    def expire(self, key):
        item = self.receipts.get(key)
        if item and item["state"] == "prepared":
            del self.receipts[key]

    def forget(self, key):
        if self.observation and self.observation["id"] == key:
            self.observation = None
