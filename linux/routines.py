"""Reusable plans owned by one paired phone."""
import asyncio
from datetime import datetime
import json
import os
import re
import secrets

import events
import workflow
from tasks import plan

UNATTENDED = {"hotkey", "move_pointer", "click", "scroll", "close_window", "close_site",
              "shutdown", "restart", "key", "shortcut", "app_action"}


class Routines:
    def __init__(self, tasks, folder):
        self.tasks = tasks
        self.path = folder / "routines.json"
        self.rows = json.loads(self.path.read_text()) if self.path.exists() else {}
        self.worker = None

    def commit(self, rows):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(rows, ensure_ascii=False))
        os.replace(tmp, self.path)
        self.rows = rows

    def revoke(self, owner):
        if any(r["owner"] == owner for r in self.rows.values()):
            self.commit({k: r for k, r in self.rows.items() if r["owner"] != owner})

    def validate(self, owner, item):
        action, value, delay = plan(item)
        trigger = item["trigger"]
        events.validate(trigger)
        at = item["at"]
        if not isinstance(at, str) or at and not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", at):
            raise ValueError("Use HH:MM in laptop time")
        if sum(map(bool, (at, trigger, delay))) > 1:
            raise ValueError("Choose one schedule or event")
        self.tasks.check(owner, action, True)
        steps = workflow.steps(value, plan) if action == "workflow" else [dict(action=action, value=value)]
        for step in steps:
            op = step["action"]
            if op in ("private_window", "open_link") or op == "browse" and "|private|" in step["value"]:
                raise ValueError("Keep private windows and raw links out of routines")
            if at and op in UNATTENDED:
                raise ValueError("This action needs a manual run")
            if action == "workflow":
                self.tasks.check_step(owner, step)
        if action == "wait":
            raise ValueError("Add an action after waiting")

    def run(self, row):
        owner = row["owner"]
        self.validate(owner, row)
        if any(job.get("routine") == row["id"] and job["state"] in ("pending", "running")
               for job in self.tasks.jobs):
            raise ValueError("Routine already active. Check History.")
        self.tasks.submit(owner, dict(row, confirmed=True, text=row["name"]), routine=row["id"])
        return self.tasks.jobs[0]["id"]

    def handle(self, owner, msg):
        if owner not in self.tasks.host.devices:
            raise ValueError("Phone unpaired")
        op = msg.get("op")
        rows = [r for r in self.rows.values() if r["owner"] == owner]
        if op == "routine_list":
            return [{k: v for k, v in r.items() if k != "owner"} for r in rows]
        key = msg.get("id", "")
        if not isinstance(key, str):
            raise ValueError("Invalid routine")
        old = self.rows.get(key)
        if (key or op != "routine_save") and (not old or old["owner"] != owner):
            raise ValueError("Routine unavailable")
        if msg.get("confirmed") is not True:
            raise ValueError("Review this routine first")
        if old and msg.get("revision") != old["revision"]:
            raise ValueError("Routine changed. Refresh before continuing.")
        if op == "routine_run":
            return self.run(old)
        if op == "routine_delete":
            self.commit({k: r for k, r in self.rows.items() if k != key})
            return "Routine removed. Already started tasks remain in History."
        if op != "routine_save":
            raise ValueError("Unknown routine request")
        name = msg.get("name")
        if not isinstance(name, str) or not name.strip() or not name.isprintable() or len(name) > 48:
            raise ValueError("Choose a name up to 48 characters")
        if not key and len(rows) >= 32:
            raise ValueError("Remove a routine first")
        if any(r["name"].casefold() == name.strip().casefold() and r["id"] != key for r in rows):
            raise ValueError("Choose a different routine name")
        key = key or secrets.token_hex(12)
        action, value, delay = plan(msg)
        row = dict(id=key, owner=owner, revision=secrets.token_hex(8), name=name.strip(),
                   action=action, value=value, delay=delay, trigger=msg.get("trigger", ""), at=msg.get("at", ""))
        self.validate(owner, row)
        if old and old.get("day"):
            row["day"] = old["day"]
        self.commit({**self.rows, key: row})
        return "Routine saved"

    def tick(self, now):
        day = now.date().isoformat()
        for key in list(self.rows):
            row = self.rows[key]
            if row["at"] != now.strftime("%H:%M") or row.get("day", "") >= day:
                continue
            # Claim the date before dispatch, including a repeated DST hour.
            row = dict(row, day=day, last="Starting")
            self.commit({**self.rows, key: row})
            try:
                self.run(row)
                result = "See History"
            except (ValueError, OSError) as error:
                result = str(error)[:100]
            self.commit({**self.rows, key: dict(row, last=result)})

    async def watch(self):
        while True:
            try:
                self.tick(datetime.now())
            except OSError:
                pass
            await asyncio.sleep(10)
