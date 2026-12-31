"""Exercise fragmented VP8 reads, resize, flow control and invalid input."""
import asyncio
import subprocess
from types import SimpleNamespace
from unittest.mock import patch

from window_video import VideoSlot, encoder, read_frame, validate


def envelope(data):
    return (b"--orbix\r\nContent-Type: video/x-vp8\r\nContent-Length: %d\r\n\r\n" % len(data)
            + data + b"\r\n")


async def run():
    source = SimpleNamespace(ready=asyncio.Event(), check=lambda: None)
    slot = VideoSlot()
    reader = asyncio.StreamReader(limit=4096)
    for n in range(2052):
        w, h = 1 + (n * 3) % 1280, 1 + (n * 29) % 1280
        key = b"\x10\0\0\x9d\1*" + w.to_bytes(2, "little") + h.to_bytes(2, "little")
        delta = b"\x11\0\0\xff\xd9\r\n--orbix" + bytes(n % 7000)
        stream = envelope(key) + envelope(delta)
        cut = n % len(stream)
        reader.feed_data(stream[:cut])
        task = asyncio.create_task(read_frame(reader))
        await asyncio.sleep(0)
        reader.feed_data(stream[cut:])
        assert await task == key
        assert await read_frame(reader) == delta
        validate(key, 1280, True)
        validate(delta, 1280, False)
        for bad in (key[:9], key[:6] + b"\0\0\0\0", delta, b"", key[:6] + b"\xff\xff\xff\xff"):
            try:
                validate(bad, 1280, True)
            except ValueError:
                continue
            raise AssertionError("Invalid start accepted")
        for frame in (key, delta):
            offer = asyncio.create_task(slot.offer(source, frame))
            await source.ready.wait()
            assert not offer.done()
            assert await slot.take(source) == frame
            await offer
    with patch.object(source.ready, "wait", side_effect=TimeoutError):
        assert await slot.take(source) is None
    for header in (b"invalid", b"--orbix\r\nContent-Type: video/x-vp8\r\nContent-Length: 2097153"):
        reader.feed_data(header + b"\r\n\r\n")
        try:
            await read_frame(reader)
        except ValueError:
            continue
        raise AssertionError("Bad length accepted")
    print("2052 fragmented key/delta, invalid start and backpressure cases passed")


def rates():
    for rate in (0, 30, 60, 144):
        cmd = ["gst-launch-1.0", "-q", "videotestsrc", "num-buffers=72", "!",
               f"video/x-raw,format=I420,width=320,height=240,framerate={rate}/1",
               "!", *encoder(["jpegenc"], "smooth")]
        data = subprocess.check_output(cmd, timeout=8)
        count = data.count(b"--orbix\r\n")
        if rate == 0:
            assert count > 0
        elif rate == 144:
            assert 29 <= count <= 31, count
        else:
            assert count == 72, count
    print("Variable, 30, 60 and 144 Hz pipeline checks passed")


if __name__ == "__main__":
    asyncio.run(run())
    rates()
