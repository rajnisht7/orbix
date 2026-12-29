"""Bound speaker latency even when the phone stalls."""
import asyncio
import struct
import time

BLOCK = 1920  # 10 ms, stereo PCM
WINDOW = 4


async def stream(source, reader, writer, route=None):
    pending = asyncio.Queue(maxsize=2)
    slots = asyncio.BoundedSemaphore(WINDOW)

    async def capture():
        while True:
            data = await source.readexactly(BLOCK)
            if pending.full():
                pending.get_nowait()
            pending.put_nowait(struct.pack(">Q", time.monotonic_ns()) + data)

    async def transmit():
        while True:
            await asyncio.wait_for(slots.acquire(), 8)
            packet = await pending.get()
            writer.write(bytes([route.status]) + packet if route else packet)
            await asyncio.wait_for(writer.drain(), 3)

    async def feedback():
        while True:
            ack = await reader.readexactly(1)
            if route is not None and ack in (b"S", b"A"):
                include = ack == b"S"
                if include != route.include_shared:
                    route.include_shared = include
                    route.changed.set()
            elif ack != b"+":
                raise ValueError("Invalid audio acknowledgement")
            slots.release()

    jobs = [asyncio.create_task(job()) for job in (capture, transmit, feedback)]
    try:
        done, _ = await asyncio.wait(jobs, return_when=asyncio.FIRST_COMPLETED)
        for job in done:
            job.result()
    finally:
        for job in jobs:
            job.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)
