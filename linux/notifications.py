"""Session-only notification forwarding for paired phones."""
import asyncio
import json
import re
import secrets
import time

from dbus_next import Message, MessageType, NameFlag
from dbus_next.aio import MessageBus

SERVICE = "org.freedesktop.Notifications"
PATH = "/org/freedesktop/Notifications"
BRIDGE = "org.orbix.NotificationBridge"
LIMIT = 40


def text(value, size):
    if not isinstance(value, str):
        raise ValueError("Invalid notification")
    return " ".join(value.split())[:size]


def sensitive(title, body):
    return bool(re.search(r"(?i)\b(otp|password|passcode|verification code|security code|2fa|pin)\b|(?<!\d)\d{4,8}(?!\d)",
                          title + " " + body))


def token():
    return secrets.token_hex(16)


class Session:
    def __init__(self, writer):
        self.writer = writer
        self.phone = {}
        self.desktop = {}
        self.pending = set()
        self.status = "Connected"

    def emit(self, **packet):
        if self.writer.is_closing():
            return
        if self.writer.transport.get_write_buffer_size() > 65536:
            self.writer.close()
            return
        self.writer.write(json.dumps(packet, ensure_ascii=False).encode() + b"\n")

    def post(self, msg):
        key = msg.get("id")
        if not isinstance(key, str) or not re.fullmatch("[0-9a-f]{32}", key):
            raise ValueError("Invalid notification ID")
        op = msg.get("op")
        if op == "remove":
            self.phone.pop(key, None)
        elif op == "result" and key in self.pending:
            self.pending.remove(key)
            self.status = "Reply handed to phone app" if msg.get("ok") is True else "Reply unavailable or expired"
        elif op == "post":
            title, body = text(msg.get("title"), 120), text(msg.get("body"), 480)
            if sensitive(title, body) or not (title or body):
                return
            self.phone[key] = (text(msg.get("app"), 60), title, body, msg.get("reply") is True)
            if len(self.phone) > LIMIT:
                del self.phone[next(iter(self.phone))]
        else:
            raise ValueError("Unknown notification operation")

    def reply(self, key, message):
        row = self.phone.get(key)
        if not row or not row[3] or not message.strip() or len(message) > 500 or self.writer.is_closing():
            raise ValueError("Reply unavailable. Use 1 to 500 characters.")
        self.phone[key] = (*row[:3], False)
        if len(self.pending) >= LIMIT:
            self.writer.close()
            raise ValueError("Too many replies awaiting confirmation")
        self.pending.add(key)
        self.status = "Waiting for phone"
        self.emit(op="reply", id=key, text=message)


class Bridge:
    def __init__(self):
        self.enabled = set()
        self.sessions = {}
        self.worker = None
        self.source = "Enable sharing to start"
        self.plasma = ""
        self.last_poll = 0
        self.queue = {}
        self.sent = {}

    def enable(self, owner, enabled):
        if enabled:
            self.enabled.add(owner)
            if not self.worker or self.worker.done():
                self.worker = asyncio.create_task(self.watch())
        else:
            self.enabled.discard(owner)
            session = self.sessions.get(owner)
            if session:
                self.drop(owner, session)
            if not self.enabled:
                self.close()

    def drop(self, owner, session):
        if self.sessions.get(owner) is session:
            del self.sessions[owner]
        session.phone.clear()
        session.desktop.clear()
        for pending in (self.queue, self.sent):
            for key, item in list(pending.items()):
                if item[0] is session:
                    del pending[key]
        session.writer.close()

    def close(self):
        for owner, session in list(self.sessions.items()):
            self.drop(owner, session)
        self.enabled.clear()
        if self.worker:
            self.worker.cancel()
            self.worker = None
        self.source = "Off"
        self.last_poll = 0

    def widget(self):
        return self.last_poll > 0 and time.monotonic() - self.last_poll < 5

    def remove(self, number):
        for session in self.sessions.values():
            for key, record in list(session.desktop.items()):
                if record[0] == number:
                    del session.desktop[key]
                    session.emit(op="remove", id=key)
        for key, item in list(self.queue.items()):
            if item[1]["number"] == number:
                del self.queue[key]
                item[0].emit(op="result", ok=False)

    def notify(self, args):
        number, app, replaces, _, summary, body, actions, hints, _ = args
        self.remove(number)
        if replaces and replaces != number:
            self.remove(replaces)
        title, content = text(summary, 120), text(body, 480)
        if (app.casefold() == "orbix" or sensitive(title, content) or not (title or content)
                or any(getattr(hints.get(key), "value", False)
                       for key in ("x-kde-private", "x-kde-sensitive", "sensitive"))):
            return
        can_reply = "inline-reply" in actions[::2] and self.widget()
        for session in self.sessions.values():
            if len(session.desktop) >= LIMIT:
                old = next(iter(session.desktop))
                del session.desktop[old]
                session.emit(op="remove", id=old)
            key = token()
            session.desktop[key] = (number, title, can_reply, time.monotonic())
            session.emit(op="post", id=key, app=text(app, 60), title=title, body=content, reply=can_reply)

    def answer(self, session, key, message):
        item = session.desktop.get(key) if isinstance(key, str) else None
        if (not self.widget() or not item or not item[2] or time.monotonic() - item[3] > 600
                or not isinstance(message, str) or not message.strip() or len(message) > 500):
            session.emit(op="result", ok=False)
            return
        self.remove(item[0])
        self.queue[key] = (session, dict(number=item[0], title=item[1], text=message, id=key), time.monotonic())

    def poll(self, ack, ok):
        self.last_poll = time.monotonic()
        if ack in self.sent:
            session, _, _ = self.sent.pop(ack)
            session.emit(op="result", ok=ok)
        if not self.queue:
            return ""
        key = next(iter(self.queue))
        self.sent[key] = self.queue.pop(key)
        return json.dumps(self.sent[key][1], ensure_ascii=False)

    def expire(self):
        for pending in (self.queue, self.sent):
            for key, (session, _, started) in list(pending.items()):
                if time.monotonic() - started > 6:
                    del pending[key]
                    session.emit(op="result", ok=False)

    async def serve(self, owner, reader, writer, read, send):
        if owner not in self.enabled:
            await send(writer, dict(op="denied"))
            return
        if owner in self.sessions:
            self.drop(owner, self.sessions[owner])
        session = self.sessions[owner] = Session(writer)
        try:
            session.emit(op="ready")
            while self.sessions.get(owner) is session:
                msg = await asyncio.wait_for(read(reader), 60)
                if self.sessions.get(owner) is not session:
                    return
                if msg.get("op") == "ping":
                    session.emit(op="pong")
                elif msg.get("op") == "reply":
                    self.answer(session, msg.get("id"), msg.get("text"))
                else:
                    session.post(msg)
                await writer.drain()
        finally:
            self.drop(owner, session)

    def dispatch(self, msg):
        if not self.enabled or not self.plasma or msg.sender != self.plasma:
            return
        if msg.message_type == MessageType.SIGNAL:
            if msg.interface == SERVICE and msg.member == "NotificationClosed" and msg.signature == "uu":
                self.remove(msg.body[0])
            return
        if msg.message_type != MessageType.METHOD_CALL:
            return
        if msg.path == "/NotificationWatcher" and msg.interface == "org.kde.NotificationWatcher":
            if msg.member == "Notify" and msg.signature == "ususssasa{sv}i":
                self.notify(msg.body)
            elif msg.member == "CloseNotification" and msg.signature == "u":
                self.remove(msg.body[0])
            else:
                return
            return Message.new_method_return(msg)
        if msg.interface == BRIDGE and msg.path == "/Bridge" and msg.member == "Poll" and msg.signature == "sb":
            self.expire()
            return Message.new_method_return(msg, "s", [self.poll(*msg.body)])

    async def watch(self):
        while self.enabled:
            bus = None
            try:
                bus = await MessageBus().connect()
                async def call(dest, path, iface, member, sig="", args=None):
                    reply = await asyncio.wait_for(bus.call(Message(destination=dest, path=path, interface=iface,
                                                          member=member, signature=sig, body=args or [])), 4)
                    if reply.message_type != MessageType.METHOD_RETURN:
                        raise ValueError("Desktop notification watcher unavailable")
                    return reply.body
                async def daemon(member, arg):
                    return await call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", member, "s", [arg])
                self.plasma, = await daemon("GetNameOwner", SERVICE)
                bus.add_message_handler(self.dispatch)
                await daemon("AddMatch", "type='signal',interface='org.freedesktop.Notifications',member='NotificationClosed'")
                await call(self.plasma, PATH, "org.kde.NotificationManager", "RegisterWatcher")
                await bus.request_name(BRIDGE, NameFlag.DO_NOT_QUEUE)
                self.source = "Plasma connected"
                while self.enabled and bus.connected:
                    await asyncio.sleep(2)
                    self.expire()
                    if await daemon("GetNameOwner", SERVICE) != [self.plasma]:
                        break
            except Exception:
                self.source = "Laptop alerts need a running KDE Plasma notification service"
            finally:
                if bus:
                    bus.remove_message_handler(self.dispatch)
                    bus.disconnect()
                if asyncio.current_task() is not self.worker:
                    return
                self.plasma = ""
                self.last_poll = 0
                for session in self.sessions.values():
                    session.desktop.clear()
                    session.emit(op="clear")
                self.queue.clear()
                self.sent.clear()
            await asyncio.sleep(5)
