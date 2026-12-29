"""Live audio and camera channels for a connected phone."""
import asyncio
from contextlib import suppress
import io
import os
import secrets
import shutil
import time

from PIL import Image, ImageOps

import audio
from display_audio import DisplayOutput
from webcam import webcam_device


TITLES = {"listen": "Laptop audio", "mic": "Phone microphone", "camera": "Phone webcam"}
PCM = ("--raw", "--format=s16le", "--rate=48000", "--client-name=Orbix")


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
        self.camera = None
        self.display = None
        self.profile_label = None
        self.route = None
        self.modules = []
        self.proc = None

    async def module(self, *args):
        number = await pactl("load-module", *args)
        if not number.isdecimal():
            raise RuntimeError("Could not create virtual audio device")
        self.modules.append(number)

    async def start(self):
        if self.kind == "camera":
            path = webcam_device(selected=self.camera)
            if not os.access(path, os.W_OK):
                raise RuntimeError("Check write access to " + path)
            command = ("ffmpeg", "-nostdin", "-loglevel", "error", "-f", "rawvideo",
                       "-pixel_format", "rgb24", "-video_size", "640x480", "-framerate", "30",
                       "-i", "pipe:0", "-threads", "1", "-pix_fmt", "yuyv422", "-f", "v4l2", path)
        elif self.kind == "listen":
            sink = await pactl("get-default-sink")
            if not sink or sink.startswith("orbix_"):
                raise RuntimeError("Choose a laptop audio output first")
            if self.display:
                route = DisplayOutput(self.display, pactl, self.profile_label)
                await self.module("module-null-sink", "sink_name=" + route.name, "rate=48000",
                                  "channels=2", "sink_properties=device.description=Orbix_Phone")
                self.route = route
                await route.start()
                if await pactl("get-default-sink") == route.name:
                    raise RuntimeError("Linux selected the phone as its default. Check audio settings.")
                sink = route.name
            command = ("parec", *PCM, "--latency-msec=20", "--process-time-msec=10",
                        "--channels=2", "--device=" + sink + ".monitor")
        else:
            sink = "orbix_" + secrets.token_hex(6)
            await self.module("module-null-sink", "sink_name=" + sink, "rate=48000",
                              "channels=1", "channel_map=mono", "sink_properties=device.description=Orbix_Input")
            await self.module("module-remap-source", "master=" + sink + ".monitor",
                              "source_name=" + sink + "_mic", "source_properties=device.description=Orbix_Microphone")
            command = ("pacat", "--playback", *PCM, "--latency-msec=40", "--channels=1", "--device=" + sink)
        if not shutil.which(command[0]):
            raise RuntimeError("Install " + command[0] + " on Linux")
        pipe = "stdout" if self.kind == "listen" else "stdin"
        self.proc = await asyncio.create_subprocess_exec(*command, **{pipe: asyncio.subprocess.PIPE})
        await asyncio.sleep(.02 if self.kind == "listen" else .12)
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
                await asyncio.sleep(max(0, start + 1 / 30 - time.monotonic()))

    async def close(self):
        if self.route:
            with suppress(OSError, RuntimeError, TimeoutError):
                await self.route.close()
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
        self.owners = {}
        self.ready = set()
        self.listener = None
        self.display_task = None
        self.closing = set()
        self.approve = self.dismiss = None

    def end_display(self, task):
        if self.display_task is task:
            self.stop(kind="listen")

    def disconnect(self, writer):
        for name in TITLES:
            if name != "listen" or self.listener is None:
                self.stop(writer, name)

    def stop(self, writer=None, kind=None):
        for name, (main, task) in self.active.items():
            if (writer is None or writer is main) and (kind is None or name == kind):
                if name not in self.closing and not task.cancelling():
                    task.cancel()

    async def serve(self, host, digest, kind, reader, writer, send, realtime=False, background=False, grants=()):
        ip = writer.get_extra_info("peername")[0]
        main = next((w for w, key in host.sessions.items() if key == digest
                     and not w.is_closing() and w.get_extra_info("peername")[0] == ip), None)
        display = kind == "display_audio"
        if display:
            kind = "listen"
            mirror = host.mirror
            if (not realtime or background or not mirror.extended or mirror.stopping
                    or mirror.control is None or mirror.owner != digest or mirror.main is not main
                    or not main or mirror.task is None):
                await send(writer, {"error": "An active second monitor is required"})
                return
            if not mirror.audio_output:
                await send(writer, {"error": "Could not identify the new Plasma 6 output"})
                return
            owner = mirror.task
            if self.owners.get(kind) == digest:
                # A previous output may still be releasing its sink.
                await asyncio.wait([self.active[kind][1]], timeout=1.5)
            if mirror.task is not owner or mirror.stopping or main.is_closing():
                return
            grants = host.approvals.get(digest, ())
        if (not isinstance(kind, str) or kind not in TITLES or kind in self.active
                or (not self.approve and kind not in grants)
                or not main or digest not in host.devices):
            await send(writer, {"error": "Stream unavailable or already active"})
            return
        self.active[kind] = main, asyncio.current_task()
        self.owners[kind] = digest
        independent = kind == "listen" and realtime and background
        if independent:
            self.listener = digest
        device = Device(kind)
        if display:
            self.display_task = owner
            from phone_browser import profile_name
            device.profile_label = profile_name(digest)
            device.display = mirror.audio_output

        async def decide():
            if kind in grants:
                return True
            if display:
                return await self.approve(kind, host.devices[digest], ip, True)
            return await self.approve(kind, host.devices[digest], ip)

        approval = asyncio.create_task(decide())
        closed = asyncio.create_task(reader.read(1))
        started = False
        try:
            done, _ = await asyncio.wait((approval, closed), timeout=100 if kind == "camera" else 45, return_when=asyncio.FIRST_COMPLETED)
            if closed in done or (not independent and main.is_closing()):
                return
            if not approval.done() or not approval.result():
                raise RuntimeError("Request declined or expired")
            if kind == "camera" and isinstance(approval.result(), str):
                device.camera = approval.result()
            setup = asyncio.create_task(device.start())
            try:
                await asyncio.shield(setup)
            finally:
                await setup
            if closed.done() or (not independent and main.is_closing()) or digest not in host.devices:
                return
            realtime = realtime and kind == "listen"
            if kind != "listen" or realtime:
                closed.cancel()
                await asyncio.gather(closed, return_exceptions=True)
            reply = {"ready": True, "audio": 2 if realtime else 1}
            if display:
                reply.update(displayAudio=True, sharedChoice=True)
            await send(writer, reply)
            started = True
            if display:
                if await asyncio.wait_for(reader.readexactly(1), 8) != b"!":
                    return
                if mirror.task is not owner or mirror.stopping:
                    return
                switch = asyncio.create_task(device.route.sync())
                try:
                    await asyncio.shield(switch)
                finally:
                    await switch
                writer.write(b"1")
            self.ready.add(kind)
            if realtime:
                if display:
                    jobs = [asyncio.create_task(device.route.follow()),
                            asyncio.create_task(audio.stream(device.proc.stdout, reader, writer, device.route))]
                    try:
                        done, _ = await asyncio.wait(jobs, return_when=asyncio.FIRST_COMPLETED)
                        for job in done:
                            job.result()
                    finally:
                        for job in jobs:
                            job.cancel()
                        await asyncio.gather(*jobs, return_exceptions=True)
                else:
                    await audio.stream(device.proc.stdout, reader, writer)
            elif kind == "listen":
                legacy = asyncio.create_task(device.run(reader, writer))
                try:
                    done, _ = await asyncio.wait((legacy, closed), return_when=asyncio.FIRST_COMPLETED)
                    if legacy in done:
                        legacy.result()
                finally:
                    legacy.cancel()
                    await asyncio.gather(legacy, return_exceptions=True)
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
                if display:
                    self.display_task = None
                if independent:
                    self.listener = None
                self.ready.discard(kind)
                del self.owners[kind]
                del self.active[kind]
                self.closing.remove(kind)
