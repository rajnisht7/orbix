"""Live audio and camera channels for a connected phone."""
import asyncio
from contextlib import suppress
import io
import os
from pathlib import Path
import secrets
import time
import shutil

from PIL import Image, ImageOps


TITLES = {"listen": "Laptop audio", "mic": "Phone microphone", "camera": "Phone webcam"}
PCM = ("--raw", "--format=s16le", "--rate=48000", "--latency-msec=40", "--client-name=Orbix")


def webcam_device(root=Path("/sys/class/video4linux")):
    for entry in sorted(root.glob("video[0-9]*")):
        if entry.name[5:].isdigit() and (entry / "name").read_text().strip() == "Orbix":
            if entry.resolve().is_relative_to("/sys/devices/virtual"):
                return "/dev/" + entry.name
    raise RuntimeError("Create a v4l2loopback device named Orbix. See the Linux guide.")


def pixels(data, rotation):
    with Image.open(io.BytesIO(data), formats=("JPEG",)) as frame:
        if frame.width > 1920 or frame.height > 1920 or frame.width * frame.height > 2073600:
            raise ValueError("Frame too large")
        image = frame.convert("RGB")
        if rotation:
            image = image.rotate(-rotation, expand=True)
        return ImageOps.pad(image, (640, 480)).tobytes()


async def pactl(*args):
    proc = await asyncio.create_subprocess_exec("pactl", *args, stdout=asyncio.subprocess.PIPE,
                                                stderr=asyncio.subprocess.DEVNULL)
    try:
        data, _ = await asyncio.wait_for(proc.communicate(), 4)
    finally:
        if proc.returncode is None:
            with suppress(ProcessLookupError):
                proc.kill()
            await proc.wait()
    if proc.returncode:
        raise RuntimeError("Check PulseAudio or PipeWire with pipewire-pulse")
    return data.decode().strip()


class Device:
    def __init__(self, kind):
        self.kind = kind
        self.modules = []
        self.proc = None

    async def module(self, *args):
        number = await pactl("load-module", *args)
        if not number.isdecimal():
            raise RuntimeError("Could not create virtual microphone")
        self.modules.append(number)

    async def start(self):
        if self.kind == "camera":
            path = webcam_device()
            if not os.access(path, os.W_OK):
                raise RuntimeError("Check write access to " + path)
            command = ("ffmpeg", "-nostdin", "-loglevel", "error", "-f", "rawvideo",
                       "-pixel_format", "rgb24", "-video_size", "640x480", "-framerate", "15",
                       "-i", "pipe:0", "-pix_fmt", "yuyv422", "-f", "v4l2", path)
        elif self.kind == "listen":
            sink = await pactl("get-default-sink")
            if not sink or sink.startswith("orbix_"):
                raise RuntimeError("Choose a laptop audio output first")
            command = ("parec", *PCM, "--channels=2", "--device=" + sink + ".monitor")
        else:
            sink = "orbix_" + secrets.token_hex(6)
            await self.module("module-null-sink", "sink_name=" + sink, "rate=48000",
                              "channels=1", "channel_map=mono", "sink_properties=device.description=Orbix_Input")
            await self.module("module-remap-source", "master=" + sink + ".monitor",
                              "source_name=" + sink + "_mic", "source_properties=device.description=Orbix_Microphone")
            command = ("pacat", "--playback", *PCM, "--channels=1", "--device=" + sink)
        if not shutil.which(command[0]):
            raise RuntimeError("Install " + command[0] + " on Linux")
        pipe = "stdout" if self.kind == "listen" else "stdin"
        self.proc = await asyncio.create_subprocess_exec(*command, **{pipe: asyncio.subprocess.PIPE})
        await asyncio.sleep(.12)
        if self.proc.returncode is not None:
            raise RuntimeError("Linux could not start " + TITLES[self.kind])

    async def run(self, reader, writer):
        if self.kind == "listen":
            while True:
                data = await self.proc.stdout.readexactly(3840)
                writer.write(data)
                await asyncio.wait_for(writer.drain(), 3)
        while True:
            if self.kind == "mic":
                data = await asyncio.wait_for(reader.readexactly(1920), 8)
            else:
                header = await asyncio.wait_for(reader.readexactly(5), 12)
                start = time.monotonic()
                length = int.from_bytes(header[:4], "big")
                if not 0 < length <= 2**21 or header[4] > 3:
                    raise ValueError("Invalid frame")
                image = await asyncio.wait_for(reader.readexactly(length), 4)
                data = await asyncio.to_thread(pixels, image, header[4] * 90)
            self.proc.stdin.write(data)
            await asyncio.wait_for(self.proc.stdin.drain(), 3)
            if self.kind == "camera":
                writer.write(b"1")
                await asyncio.wait_for(writer.drain(), 3)
                await asyncio.sleep(max(0, start + 1 / 15 - time.monotonic()))

    async def close(self):
        if self.proc:
            if self.proc.stdin:
                self.proc.stdin.close()
            with suppress(ProcessLookupError):
                self.proc.kill()
            with suppress(BrokenPipeError, ConnectionResetError):
                await self.proc.communicate()
        for number in reversed(self.modules):
            with suppress(OSError, RuntimeError, TimeoutError):
                await pactl("unload-module", number)


class Streams:
    def __init__(self):
        self.active = {}
        self.closing = set()
        self.approve = self.dismiss = None

    def stop(self, writer=None, kind=None):
        for name, (main, task) in self.active.items():
            if (writer is None or writer is main) and (kind is None or name == kind):
                if name not in self.closing and not task.cancelling():
                    task.cancel()

    async def serve(self, host, digest, kind, reader, writer, send):
        ip = writer.get_extra_info("peername")[0]
        main = next((w for w, key in host.sessions.items() if key == digest
                     and not w.is_closing() and w.get_extra_info("peername")[0] == ip), None)
        if (not isinstance(kind, str) or kind not in TITLES or kind in self.active or not self.approve
                or not main or digest not in host.devices):
            await send(writer, {"error": "Stream unavailable or already active"})
            return
        self.active[kind] = main, asyncio.current_task()
        device = Device(kind)
        approval = asyncio.create_task(self.approve(kind, host.devices[digest], ip))
        closed = asyncio.create_task(reader.read(1))
        started = False
        try:
            done, _ = await asyncio.wait((approval, closed), timeout=45, return_when=asyncio.FIRST_COMPLETED)
            if closed in done or main.is_closing():
                return
            if not approval.done() or not approval.result():
                raise RuntimeError("Request declined or expired")
            setup = asyncio.create_task(device.start())
            try:
                await asyncio.shield(setup)
            finally:
                await setup
            if closed.done() or main.is_closing() or digest not in host.devices:
                return
            if kind != "listen":
                closed.cancel()
                await asyncio.gather(closed, return_exceptions=True)
            await send(writer, {"ready": True})
            started = True
            if kind == "listen":
                audio = asyncio.create_task(device.run(reader, writer))
                try:
                    done, _ = await asyncio.wait((audio, closed), return_when=asyncio.FIRST_COMPLETED)
                    if audio in done:
                        audio.result()
                finally:
                    audio.cancel()
                    await asyncio.gather(audio, return_exceptions=True)
            else:
                await device.run(reader, writer)
        except (OSError, EOFError, TimeoutError, RuntimeError, ValueError) as error:
            if not started and not writer.is_closing():
                reason = str(error) if isinstance(error, RuntimeError) else "Check Linux audio and camera dependencies"
                await send(writer, {"error": reason})
        finally:
            self.closing.add(kind)
            writer.close()
            approval.cancel()
            closed.cancel()
            if self.dismiss:
                self.dismiss(kind)
            try:
                await asyncio.gather(approval, closed, return_exceptions=True)
                await device.close()
            finally:
                del self.active[kind]
                self.closing.remove(kind)
