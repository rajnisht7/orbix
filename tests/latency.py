"""Measure pointer lag over local TLS during a slow state read."""
import asyncio
import ssl
import statistics
import tempfile
import threading
import time
from pathlib import Path

from server import Host, read, send


class Sink:
    def __init__(self):
        self.samples = []
        self.waiting = threading.Event()
        self.done = threading.Event()

    def apply(self, msg):
        if msg["type"] == "state":
            self.waiting.set()
            self.done.wait(0.5)
            return {"type": "state"}
        self.samples.append((time.perf_counter_ns() - msg["stamp"]) / 1e6)
        if len(self.samples) == 240:
            self.done.set()


async def main(folder):
    async def approve(name, ip):
        return True

    sink = Sink()
    host = Host(folder, sink, approve)
    server = await asyncio.start_server(host.handle, "127.0.0.1", 0, ssl=host.context)
    async with server:
        port = server.sockets[0].getsockname()[1]
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.load_verify_locations(cafile=str(folder / "identity.pem"))
        r, w = await asyncio.open_connection("127.0.0.1", port, ssl=ctx, server_hostname="Orbix")
        try:
            await send(w, {"token": host.invite("127.0.0.1", port).split("|")[-1]})
            await read(r)
            await send(w, {"type": "state"})
            assert await asyncio.to_thread(sink.waiting.wait, 1)
            start = time.perf_counter()
            for i in range(240):
                await asyncio.sleep(max(0, start + i / 120 - time.perf_counter()))
                await send(w, {"type": "move", "x": 1, "stamp": time.perf_counter_ns()})
            await asyncio.wait_for(read(r), 2)
            assert await asyncio.to_thread(sink.done.wait, 2)
            assert len(sink.samples) == 240
            print("240 events, simulated pointer, TLS loopback, milliseconds")
            print("median %.3f, p95 %.3f, max %.3f" % (
                statistics.median(sink.samples), statistics.quantiles(sink.samples, n=100)[94],
                max(sink.samples)))
        finally:
            sink.done.set()
            w.close()
            host.close()


with tempfile.TemporaryDirectory() as path:
    asyncio.run(main(Path(path)))
