import asyncio
import hashlib
import json
import os
import secrets
import ssl
import subprocess
import time
from datetime import datetime, timedelta, timezone

import companion
import continuity
from routines import Routines
from notifications import Bridge
import observations
import private_tab
import skill_bridge
from clipboard_sync import Clipboard
from controls import POWER
from tasks import Tasks
import radios
from desktop import Desktop
from keyboard import Keyboard
from monitor import Monitor
from media import Media
from mirror import Mirror
from streams import Streams, TITLES
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec


def identity(folder):
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    folder.chmod(0o700)
    pem = folder / "identity.pem"
    if not pem.exists():
        key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Orbix")])
        now = datetime.now(timezone.utc)
        cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
                .public_key(key.public_key()).serial_number(x509.random_serial_number())
                .not_valid_before(now - timedelta(days=1))
                .not_valid_after(now + timedelta(days=3650)).sign(key, hashes.SHA256()))
        with pem.open("xb") as out:
            out.write(cert.public_bytes(serialization.Encoding.PEM))
            out.write(key.private_bytes(serialization.Encoding.PEM,
                                        serialization.PrivateFormat.PKCS8,
                                        serialization.NoEncryption()))
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(pem)
    cert = x509.load_pem_x509_certificate(pem.read_bytes())
    return ctx, cert.fingerprint(hashes.SHA256()).hex()


async def read(reader):
    line = await reader.readline()
    if not line:
        raise EOFError
    msg = json.loads(line)
    if not isinstance(msg, dict):
        raise ValueError
    return msg


async def send(writer, msg):
    writer.write(json.dumps(msg).encode() + b"\n")
    await writer.drain()


REQUESTS = frozenset(TITLES) | {"mirror", "window", "refresh"}


class Host:
    def __init__(self, folder, controls, approve, approve_refresh=None):
        self.context, self.pin = identity(folder)
        self.file = folder / "devices.json"
        self.devices = json.loads(self.file.read_text()) if self.file.exists() else {}
        self.policy = folder / "approvals.json"
        self.approvals = self.load_approvals()
        self.controls = controls
        self.approve = approve
        self.approve_refresh = approve_refresh or approve
        self.refreshing = set()
        self.sessions = {}
        self.mirror = Mirror()
        self.streams = Streams()
        self.clients = set()
        self.continuity = continuity.Continuity(folder)
        self.clipboard = Clipboard()
        self.media = Media()
        self.keyboard = Keyboard()
        self.focus_lock = asyncio.Lock()
        self.apps = set()
        self.network = set()
        self.agents = set()
        self.tasks = Tasks(self, folder)
        self.routines = Routines(self.tasks, folder)
        self.notifications = Bridge()
        self.companion = companion.Companion(self)
        self.skill = skill_bridge.Bridge(self, folder)
        self.sharing = set()
        self.clip_channels = {}
        self.previews = {}
        self.syncing = set()
        self.permissions = folder / "power.json"
        self.power = set(json.loads(self.permissions.read_text())) if self.permissions.exists() else set()
        self.power.intersection_update(self.devices)
        self.ticket = None
        self.lock = asyncio.Lock()

    def load_approvals(self):
        try:
            data = json.loads(self.policy.read_text())
            if isinstance(data, dict):
                return {key: frozenset(items) for key, items in data.items()
                        if key in self.devices and isinstance(items, list)
                        and all(isinstance(v, str) and v in REQUESTS | {"control", "computer", "restore"} for v in items)
                        and ("mirror" in items or not {"control", "restore"}.intersection(items))}
        except (OSError, ValueError, RecursionError):
            pass
        return {}

    def set_approvals(self, key, items):
        if key not in self.devices or not set(items) <= REQUESTS | {"control", "computer", "restore"}:
            raise ValueError("Unknown phone or permission")
        items = frozenset(items)
        if "mirror" not in items:
            items = items - {"control", "restore"}
        old = self.approvals.get(key, frozenset())
        if old == items:
            return
        updated = self.approvals.copy()
        if items:
            updated[key] = items
        else:
            updated.pop(key, None)
        tmp = self.policy.with_suffix(".tmp")
        tmp.write_text(json.dumps({k: sorted(v) for k, v in updated.items()}))
        if (old ^ items) & {"restore", "control", "mirror"}:
            self.clear_shares(key)
        os.replace(tmp, self.policy)
        self.approvals = updated
        for kind in old - items:
            if self.mirror.owner == key and (
                    (kind == "computer" and self.mirror.computer)
                    or (kind == "window" and self.mirror.window)
                    or (kind in ("mirror", "control", "restore") and not self.mirror.computer and not self.mirror.window)):
                self.mirror.stop()
            elif self.streams.owners.get(kind) == key:
                self.streams.stop(kind=kind)

    def share_path(self, key, scope):
        name = hashlib.sha256(key.encode()).hexdigest()
        return self.policy.parent / f"share-{name}-{scope}"

    def clear_shares(self, key):
        for scope in ("mirror-view", "mirror-input", "extend-view", "extend-pointer", "extend-touch"):
            self.share_path(key, scope).unlink(missing_ok=True)

    def invite(self, ip, port):
        self.ticket = secrets.token_urlsafe(32)
        self.expires = time.monotonic() + 120
        return f"deskpilot1|{ip}|{port}|{self.pin}|{self.ticket}"

    def save(self, devices):
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(devices))
        os.replace(tmp, self.file)
        self.devices = devices

    def set_power(self, digest, enabled):
        updated = self.power.copy()
        if enabled and digest in self.devices:
            updated.add(digest)
        else:
            updated.discard(digest)
        tmp = self.permissions.with_suffix(".tmp")
        tmp.write_text(json.dumps(sorted(updated)))
        os.replace(tmp, self.permissions)
        self.power = updated

    def set_sharing(self, digest, enabled):
        if enabled and digest in self.devices:
            self.sharing.add(digest)
        else:
            self.sharing.discard(digest)
            self.previews.pop(digest, None)
            self.syncing.discard(digest)
            for stream, device in list(self.clip_channels.items()):
                if device == digest:
                    stream.close()
            if not self.sharing:
                self.clipboard.cached = None

    def set_sync(self, digest, enabled):
        if enabled and digest in self.sharing:
            self.syncing.add(digest)
        else:
            self.syncing.discard(digest)

    def clip_status(self, digest):
        preview = self.previews.get(digest)
        return {"sharing": digest in self.sharing, "sync": digest in self.syncing,
                "preview": preview.ticket if preview else ""}

    def set_apps(self, digest, enabled):
        if enabled and digest in self.devices:
            self.apps.add(digest)
        else:
            self.apps.discard(digest)
            self.tasks.private_tabs.clear(digest)
            if self.mirror.owner == digest and self.mirror.computer:
                self.mirror.stop()

    def set_network(self, digest, enabled):
        if enabled and digest in self.devices:
            self.network.add(digest)
        else:
            self.network.discard(digest)

    def set_agent(self, digest, enabled):
        if enabled and digest in self.devices:
            self.agents.add(digest)
        else:
            if self.skill.owner == digest:
                self.skill.stop()
            self.companion.close(digest)
            self.agents.discard(digest)
            self.tasks.private_tabs.clear(digest)
            if self.mirror.owner == digest and self.mirror.computer:
                self.mirror.stop()

    def revoke(self, digest):
        self.companion.close(digest)
        if self.skill.owner == digest:
            self.skill.stop()
        if digest in self.approvals:
            self.set_approvals(digest, ())
        if self.streams.listener == digest:
            self.streams.stop(kind="listen")
        self.network.discard(digest)
        self.agents.discard(digest)
        self.continuity.store(digest, None)
        self.notifications.enable(digest, False)
        self.routines.revoke(digest)
        self.tasks.revoke(digest)
        self.apps.discard(digest)
        self.set_sharing(digest, False)
        if digest in self.power:
            self.set_power(digest, False)
        self.save({k: v for k, v in self.devices.items() if k != digest})
        for writer, device in list(self.sessions.items()):
            if device == digest:
                self.streams.stop(writer)
                self.mirror.stop(writer)
                writer.close()

    def close(self):
        self.companion.close()
        self.skill.stop()
        self.streams.stop()
        self.mirror.stop()
        self.notifications.close()
        if self.routines.worker:
            self.routines.worker.cancel()
        self.tasks.close()
        self.previews.clear()
        self.syncing.clear()
        self.keyboard.close()
        self.media.close()
        self.ticket = None
        for client in list(self.clients):
            client.close()

    async def refresh(self, digest, reader, writer):
        automatic = "refresh" in self.approvals.get(digest, ())
        if digest not in self.devices or (not automatic and self.approve_refresh is None):
            await send(writer, {"type": "unpaired"})
            return False
        if digest in self.refreshing:
            await send(writer, {"type": "busy"})
            return False
        if automatic:
            for previous, device in list(self.sessions.items()):
                if device == digest:
                    previous.close()
            return True
        self.refreshing.add(digest)
        try:
            await send(writer, {"type": "pending"})
            approval = asyncio.create_task(self.approve_refresh(
                self.devices[digest], writer.get_extra_info("peername")[0]))
            closed = asyncio.create_task(reader.read(1))
            try:
                done, _ = await asyncio.wait((approval, closed), timeout=46, return_when=asyncio.FIRST_COMPLETED)
                if closed in done or writer.is_closing():
                    return False
                if approval not in done or not approval.result() or digest not in self.devices:
                    await send(writer, {"type": "denied"})
                    return False
                for previous, device in list(self.sessions.items()):
                    if device == digest:
                        previous.close()
                return True
            finally:
                for task in (approval, closed):
                    task.cancel()
                await asyncio.gather(approval, closed, return_exceptions=True)
        finally:
            self.refreshing.discard(digest)

    async def handle(self, reader, writer):
        self.clients.add(writer)
        try:
            hello = await asyncio.wait_for(read(reader), 8)
            token = hello.get("token")
            if not isinstance(token, str) or len(token) != 43 or not token.isascii():
                return
            digest = hashlib.sha256(token.encode()).hexdigest()
            grants = self.approvals.get(digest, ())
            if hello.get("channel") == "notifications":
                if digest in self.devices:
                    await self.notifications.serve(digest, reader, writer, read, send)
                return
            if hello.get("channel") == "stream":
                await self.streams.serve(self, digest, hello.get("kind"), reader, writer, send,
                                         hello.get("audio") == 2, hello.get("background") is True,
                                         grants=grants)
                return
            if hello.get("channel") in ("computer", "computer_tab"):
                thread = None
                if hello["channel"] == "computer_tab":
                    thread = hello.get("thread")
                    if not isinstance(thread, str) or not self.tasks.private_tabs.available(digest, thread):
                        await send(writer, {"error": "Private tab unavailable"})
                        return
                await self.mirror.serve(self, digest, reader, writer, read, send, grants=grants, computer=True,
                                        rounds=hello.get("rounds"), thread=thread)
                return
            if hello.get("channel") == "extend":
                profile = hello.get("profile")
                if not isinstance(profile, str):
                    await send(writer, {"error": "Choose a display profile"})
                    return
                await self.mirror.serve(self, digest, reader, writer, read, send, live=True,
                                        grants=grants, profile=profile, touch=hello.get("touch", False),
                                        independent=hello.get("independent", False))
                return
            if hello.get("channel") == "surface":
                if hello.get("surface") not in ("window", "browser") or hello.get("profile") != "smooth":
                    await send(writer, {"error": "Invalid browser capture request"})
                    return
                await self.mirror.serve(self, digest, reader, writer, read, send,
                                        live=True, grants=grants, window="smooth", surface=hello["surface"],
                                        video=hello.get("video") == "vp8")
                return
            if hello.get("channel") == "window":
                await self.mirror.serve(self, digest, reader, writer, read, send,
                                        live=True, grants=grants, window=hello.get("profile") or "",
                                        video=hello.get("video") == "vp8")
                return
            if hello.get("channel") == "mirror":
                await self.mirror.serve(self, digest, reader, writer, read, send, hello.get("live") is True,
                                        hello.get("context") is True, grants=grants)
                return
            if hello.get("channel") == "clipboard":
                if digest not in self.devices or digest not in self.sharing:
                    await send(writer, {"type": "error", "reason": "Enable clipboard for this phone on Linux"})
                    return
                self.clip_channels[writer] = digest
                await send(writer, {"type": "ready"})

                def allowed():
                    return digest in self.sharing and digest in self.devices and not writer.is_closing()

                try:
                    await self.clipboard.serve(reader, writer, allowed, read, send,
                                               lambda: self.previews.get(digest), lambda: digest in self.syncing)
                except (OSError, ValueError) as exc:
                    if allowed():
                        await send(writer, {"type": "error", "reason": str(exc)[:100]})
                return
            ready = {"type": "ready"}
            if hello.get("refresh") is True:
                if not await self.refresh(digest, reader, writer) or digest not in self.devices:
                    return
            elif digest not in self.devices:
                if not self.ticket or not secrets.compare_digest(token, self.ticket):
                    return
                self.ticket = None
                if time.monotonic() >= self.expires:
                    return
                name = str(hello.get("name", "Phone"))[:40]
                name = "".join(c for c in name if c.isprintable())
                if not await self.approve(name, writer.get_extra_info("peername")[0]):
                    return
                ready["token"] = secrets.token_urlsafe(32)
                digest = hashlib.sha256(ready["token"].encode()).hexdigest()
                self.save({**self.devices, digest: name})
            self.sessions[writer] = digest
            await send(writer, ready)
            await self.serve(reader, writer, digest)
        except (EOFError, ValueError, OSError, TimeoutError, RecursionError):
            pass
        finally:
            self.clip_channels.pop(writer, None)
            self.clients.discard(writer)
            self.streams.disconnect(writer)
            self.mirror.stop(writer)
            self.sessions.pop(writer, None)
            writer.close()

    async def automation(self, digest, msg, writer):
        op = msg.get("op")
        serial = msg.get("serial")
        reply = {"type": "automation", "op": op, "serial": serial if type(serial) is int else 0}
        try:
            if digest not in self.devices or writer.is_closing():
                return
            if isinstance(op, str) and op.startswith("routine_"):
                result = self.routines.handle(digest, msg)
                if op == "routine_list":
                    reply["rows"] = result
                elif op == "routine_run":
                    reply.update(id=result, note="Routine started · See Agent history")
                else:
                    reply["note"] = result
            elif op == "capabilities":
                if msg.get("chat") is True:
                    permissions = {
                        "agent": digest in self.agents, "appsAndKeyboard": digest in self.apps,
                        "power": digest in self.power, "connections": digest in self.network,
                        "clipboard": digest in self.sharing, "clipboardSync": digest in self.syncing,
                        "continuity": digest in self.continuity.enabled,
                        "autoApproved": sorted(self.approvals.get(digest, ())),
                    }
                    catalog = await self.tasks.capabilities(digest) if permissions["agent"] else {}
                    reply["catalog"] = dict(catalog, permissions=permissions)
                    if permissions["agent"] and permissions["appsAndKeyboard"]:
                        reply["catalog"]["computer"] = self.mirror.task is None and (
                            bool(self.mirror.approve) or "computer" in self.approvals.get(digest, ()))
                        reply["catalog"]["privateTabs"] = True
                        reply["catalog"]["tabVision"] = reply["catalog"]["computer"]
                        thread = msg.get("thread")
                        if isinstance(thread, str) and self.tasks.private_tabs.available(digest, thread):
                            catalog["actions"].append("private_window")
                            catalog["tools"]["private_window"] = list(private_tab.CONTROLS)
                else:
                    reply["catalog"] = await self.tasks.capabilities(digest, msg.get('dynamic') is True)
            elif op == "endChat":
                thread = msg.get("thread")
                if isinstance(thread, str) and len(thread) == 32:
                    self.tasks.private_tabs.clear(digest, thread)
                return
            elif op == "observe":
                tool = msg.get("tool")
                if tool == "readings":
                    reply["facts"] = (await self.tasks.capabilities(digest))["readings"]
                else:
                    reply["facts"] = await observations.observe(self.tasks, digest, tool, msg.get("target"), writer)
                if writer.is_closing():
                    return
            elif op in ("wifi", "bluetooth"):
                if digest not in self.network:
                    raise ValueError("Enable Connections for this phone on Linux")
                enabled, rows = await asyncio.to_thread(radios.wifi if op == "wifi" else radios.bluetooth)
                if digest not in self.network:
                    raise ValueError("Connections access disabled")
                reply.update(enabled=enabled, rows=[[key, name[:100], active] for key, name, active in rows[:100]])
            elif op == "result":
                item = next((j for j in self.tasks.history(digest) if j["id"] == msg.get("id")), None)
                if not item:
                    raise ValueError("Task unavailable")
                if item.get("missing"):
                    reply["missing"] = item["missing"]
                reply.update(id=item["id"], state=item["state"], reason=item["reason"],
                             progress=item.get("progress", ""))
            elif op == "history":
                reply["rows"] = self.tasks.history(digest)
            elif op == "cancel":
                self.tasks.cancel(digest, msg)
                reply.update(note="Stopping after the current action", id=msg["id"])
            elif op == "delete":
                self.tasks.delete(digest, msg)
                reply.update(note="Task deleted", id=msg["id"])
            elif op in ("add", "edit", "radio"):
                reply["note"] = self.tasks.submit(digest, msg)
                reply["id"] = self.tasks.jobs[0]["id"]
            else:
                raise ValueError("Invalid request")
            rows = reply.pop("rows", None)
            if rows is not None:
                size = 1 if op in ("history", "routine_list") else 3
                for index in range(0, max(1, len(rows)), size):
                    if digest not in self.devices or writer.is_closing():
                        return
                    await send(writer, {**reply, "rows": rows[index:index+size], "more": index+size < len(rows)})
            else:
                await send(writer, reply)
        except (ValueError, OSError) as exc:
            await send(writer, {**reply, "error": str(exc)[:180]})

    async def serve(self, reader, writer, digest):
        queue = asyncio.Queue(maxsize=24)
        monitor = Monitor()
        desktop = Desktop(self.keyboard, self.focus_lock)

        def can_use_apps():
            return digest in self.devices and digest in self.apps and not writer.is_closing()

        handoff = continuity.Session(self, digest, can_use_apps)

        async def commands():
            while True:
                msg = await queue.get()
                action = msg.get("type")
                if action == "companion":
                    if writer.is_closing() or self.sessions.get(writer) != digest:
                        return
                    serial = msg.get("serial")
                    if type(serial) is not int:
                        continue
                    try:
                        payload = self.companion.request(digest, msg)
                    except (ValueError, UnicodeError) as error:
                        payload = {"error": str(error)[:150]}
                    reply = dict(type="companion", serial=serial, **payload)
                    if len(json.dumps(reply)) >= 16000:
                        reply = dict(type="companion", serial=serial, error="Session output too large")
                    await send(writer, reply)
                    continue
                if action == "automation":
                    await self.automation(digest, msg, writer)
                    continue
                if action == "desktop":
                    await desktop.respond(msg, can_use_apps, lambda reply: send(writer, reply))
                    continue
                async with self.lock:
                    if digest not in self.devices or writer.is_closing():
                        return
                    try:
                        if action == "key":
                            if not can_use_apps():
                                result = {"type": "error", "action": action, "reason": "Enable Apps for this phone on Linux"}
                            elif "text" in msg:
                                session = msg.pop("_viewer", None)

                                def allowed(session=session):
                                    return (session is not None and self.mirror.task is session
                                            and self.mirror.main is writer and self.mirror.owner == digest
                                            and self.mirror.control and not self.mirror.computer
                                            and not self.mirror.stopping and can_use_apps())

                                if not allowed():
                                    result = {"type": "error", "action": action,
                                              "reason": "Enable viewer control before typing"}
                                else:
                                    async with self.focus_lock:
                                        await asyncio.to_thread(self.keyboard.type_text, msg["text"], allowed)
                                    result = None
                            else:
                                async with self.focus_lock:
                                    await asyncio.to_thread(self.keyboard.press, msg.get("key"), msg.get("mods", 0), can_use_apps)
                                result = None
                        elif action == "media":
                            result = await self.media.handle(msg)
                            if type(msg.get("serial")) is int:
                                result["serial"] = msg["serial"]
                        elif action == "sync":
                            if type(msg.get("enabled")) is not bool or digest not in self.sharing:
                                raise ValueError("Clipboard access required")
                            self.set_sync(digest, msg["enabled"])
                            result = {"type": "clipStatus", **self.clip_status(digest)}
                        elif action == "stats":
                            result = await asyncio.to_thread(monitor.sample)
                            result["apps"] = can_use_apps()
                            result["continuity"] = digest in self.continuity.enabled
                            result["revision"] = self.continuity.revision
                            result["power"] = digest in self.power
                            result.update(self.clip_status(digest))
                        elif action in POWER and digest not in self.power:
                            result = {"type": "error", "action": action,
                                      "reason": "Enable power controls for this phone on Linux"}
                        else:
                            result = await asyncio.to_thread(self.controls.apply, msg)
                    except (ValueError, OSError, ImportError, subprocess.SubprocessError):
                        result = {"type": "error", "action": action}
                        if action == "key":
                            result["reason"] = "Keyboard unavailable. Check /dev/uinput access on Linux."
                        if action == "brightness":
                            result["reason"] = "Check backlight selection and write permissions on Linux"
                if result:
                    await send(writer, result)

        transfer = None
        worker = asyncio.create_task(commands())
        try:
            while digest in self.devices and not writer.is_closing():
                msg = await asyncio.wait_for(read(reader), 65)
                if digest not in self.devices or writer.is_closing():
                    break
                action = msg.get("type")
                if not isinstance(action, str):
                    raise ValueError
                if action in ("move", "scroll", "left", "right"):
                    try:
                        self.controls.apply(msg)
                    except (ValueError, OSError, ImportError, subprocess.SubprocessError):
                        await send(writer, {"type": "error", "action": action})
                elif action == "continuity":
                    if transfer and not transfer.done():
                        await send(writer, dict(type=action, serial=msg.get("serial"), error="Handoff busy"))
                    else:
                        if transfer:
                            transfer.result()
                        transfer = asyncio.create_task(handoff.handle(msg, lambda reply: send(writer, reply)))
                elif queue.full() or worker.done():
                    break
                else:
                    if action == "key" and "text" in msg:
                        msg["_viewer"] = self.mirror.task if self.mirror.control and can_use_apps() else None
                    queue.put_nowait(msg)
        finally:
            jobs = [worker] if transfer is None else [worker, transfer]
            for job in jobs:
                job.cancel()
            await asyncio.gather(*jobs, return_exceptions=True)
