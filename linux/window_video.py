"""Transport whole VP8 frames in decode order."""
import asyncio
import re

HEADER = re.compile(rb"(?:\r\n)?--orbix\r\nContent-Type: video/x-vp8\r\nContent-Length: ([0-9]{1,7})\r\n\r\n")


def encoder(filters, quality):
    rate = 1700000 if quality == "light" else 3500000
    end = filters.index("jpegenc")
    # Some portal buffers have no duration. Keep timestamps and give videorate a valid time base.
    return [*filters[:end], "capssetter", "caps=video/x-raw,framerate=(fraction)60/1",
            "!", "videorate", "drop-only=true", "max-rate=60",
            "!", "vp8enc", "deadline=1", "cpu-used=12", "threads=4",
            "lag-in-frames=0", "keyframe-max-dist=60", "end-usage=cbr", f"target-bitrate={rate}",
            "buffer-size=200", "buffer-initial-size=100", "buffer-optimal-size=100",
            "!", "multipartmux", "boundary=orbix", "!", "fdsink", "fd=1", "sync=false"]


def validate(frame, limit, first):
    if not 3 <= len(frame) <= 2**21:
        raise ValueError("Invalid VP8 length")
    if frame[0] & 1:
        if first:
            raise ValueError("Expected a key frame")
        return
    if len(frame) < 10 or frame[3:6] != b"\x9d\x01\x2a":
        raise ValueError("Invalid VP8 key frame")
    for offset in (6, 8):
        dimension = int.from_bytes(frame[offset:offset+2], "little")
        if not 0 < dimension <= limit:
            raise ValueError("Invalid VP8 dimensions")


async def read_frame(reader):
    header = await reader.readuntil(b"\r\n\r\n")
    match = HEADER.fullmatch(header)
    if not match or not 3 <= (size := int(match[1])) <= 2**21:
        raise ValueError("Invalid video packet")
    return await reader.readexactly(size)


class VideoSlot:
    """Apply backpressure before encoding. Never discard a reference frame."""

    def __init__(self):
        self.free = asyncio.Event()
        self.frame = None

    async def offer(self, source, frame):
        self.free.clear()
        self.frame = frame
        source.ready.set()
        await self.free.wait()

    async def take(self, source):
        try:
            await asyncio.wait_for(source.ready.wait(), 1.5)
        except TimeoutError:
            source.check()
            return None
        source.check()
        source.ready.clear()
        data, self.frame = self.frame, None
        self.free.set()
        return data
