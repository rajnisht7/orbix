import asyncio
import hashlib
import io
import os
import shutil
import secrets
from asyncio.subprocess import DEVNULL, PIPE

from PIL import Image, ImageOps

LIMIT = {"text": 256 * 1024, "image": 8 * 1024 * 1024}


def fingerprint(kind, data):
    return hashlib.sha256(kind.encode() + data).hexdigest()


def validate(kind, data):
    if not data or len(data) > LIMIT[kind]:
        raise ValueError("Unsupported clipboard size")
    if kind == "text":
        data.decode("utf-8")
        return data
    try:
        with Image.open(io.BytesIO(data), formats=("PNG", "JPEG", "WEBP")) as image:
            if image.width * image.height > 16_000_000:
                raise ValueError("Image exceeds 16 MP")
            image.load()
            if image.format == "PNG":
                return data
            buf = io.BytesIO()
            ImageOps.exif_transpose(image).convert("RGBA").save(buf, "PNG")
            if buf.tell() > LIMIT[kind]:
                raise ValueError("PNG exceeds 8 MiB")
            return buf.getvalue()
    except (Image.DecompressionBombError, OSError, SyntaxError) as error:
        raise ValueError("Invalid clipboard image") from error


async def output(args, limit):
    process = await asyncio.create_subprocess_exec(*args, stdout=PIPE, stderr=DEVNULL)
    data = bytearray()
    try:
        async with asyncio.timeout(4):
            while chunk := await process.stdout.read(65536):
                data.extend(chunk)
                if len(data) > limit:
                    raise ValueError("Clipboard too large")
            if await process.wait():
                raise OSError("Clipboard read failed")
            return bytes(data)
    finally:
        if process.returncode is None:
            process.kill()
            await process.communicate()


class Preview:
    """Keep recent phone copies until the viewer closes."""
    def __init__(self):
        self.ticket = secrets.token_hex(12)
        self.items = []
        self.current = None

    def update(self, kind, data):
        self.current = fingerprint(kind, data) if data else ""
        if not data:
            return
        self.items = [(kind, data, self.current)] + [i for i in self.items if i[2] != self.current][:7]
        while sum(len(i[1]) for i in self.items) > 12 * 1024 * 1024:
            self.items.pop()


class Clipboard:
    def __init__(self):
        self.wayland = bool(os.getenv("WAYLAND_DISPLAY"))
        self.lock = asyncio.Lock()
        self.cached = None

    async def get(self):
        tool = "wl-paste" if self.wayland else "xclip"
        if not shutil.which(tool) or (self.wayland and not shutil.which("wl-copy")):
            raise FileNotFoundError("Install wl-clipboard on Wayland or xclip on X11")
        query = ["wl-paste", "--no-newline", "--type"] if self.wayland else [
            "xclip", "-selection", "clipboard", "-out", "-target"]
        try:
            listing = await output(["wl-paste", "--list-types"] if self.wayland
                                   else query + ["TARGETS"], 65536)
        except FileNotFoundError:
            raise
        except OSError:
            return "", b"", ""
        types = listing.decode(errors="replace").splitlines()
        if any(t in types for t in ("application/x-kde-passwordManagerHint", "x-kde-passwordManagerHint")):
            raise ValueError("Sensitive clipboard item")
        for target in ("image/png", "image/jpeg", "image/webp", "text/plain;charset=utf-8",
                       "UTF8_STRING", "text/plain", "text/plain;charset=UTF-8"):
            if target not in types:
                continue
            kind = "image" if target.startswith("image/") else "text"
            raw = await output(query + [target], LIMIT[kind])
            if not raw:
                break
            key = fingerprint(kind, raw)
            if not self.cached or self.cached[0] != key:
                data = await asyncio.to_thread(validate, kind, raw)
                self.cached = key, (kind, data, fingerprint(kind, data))
            return self.cached[1]
        self.cached = None
        return "", b"", ""

    async def put(self, kind, data):
        target = "image/png" if kind == "image" else ("text/plain;charset=utf-8" if self.wayland else "UTF8_STRING")
        args = ["wl-copy", "--type", target] if self.wayland else [
            "xclip", "-selection", "clipboard", "-in", "-target", target]
        process = await asyncio.create_subprocess_exec(*args, stdin=PIPE, stdout=DEVNULL, stderr=DEVNULL)
        try:
            await asyncio.wait_for(process.communicate(data), 5)
            if process.returncode:
                raise OSError("Clipboard write failed")
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
        self.cached = None

    async def serve(self, reader, writer, allowed, read, send, preview=lambda: None, syncing=lambda: False):
        while allowed():
            request = await asyncio.wait_for(read(reader), 25)
            action = request.get("type")
            if action == "ping":
                await send(writer, {"type": "pong"})
                continue
            if action == "preview" and request.get("size") == 0:
                kind, data = "", b""
            elif action in ("preview", "put"):
                kind, size = request.get("kind"), request.get("size")
                if not isinstance(kind, str) or type(size) is not int or not 0 < size <= LIMIT.get(kind, 0):
                    raise ValueError("Unsupported clipboard size")
                raw = await asyncio.wait_for(reader.readexactly(size), 20)
                data = await asyncio.to_thread(validate, kind, raw)
            elif action != "get":
                raise ValueError("Unknown clipboard request")
            if action == "preview":
                view = preview()
                if allowed() and view and view.ticket == request.get("ticket"):
                    view.update(kind, data)
                await send(writer, {"type": "previewed"})
                continue
            async with self.lock:
                if not allowed():
                    return
                current, content, key = await self.get()
                if not allowed():
                    return
                if action == "put":
                    if (request.get("auto") and not syncing()) or request.get("seen") != key:
                        await send(writer, {"type": "conflict"})
                        continue
                    await self.put(kind, data)
                    await send(writer, {"type": "saved", "key": fingerprint(kind, data)})
                else:
                    if key == request.get("seen"):
                        content = b""
                    await send(writer, {"type": "clip", "kind": current, "key": key, "size": len(content)})
                    if content:
                        writer.write(content)
                        await asyncio.wait_for(writer.drain(), 20)
