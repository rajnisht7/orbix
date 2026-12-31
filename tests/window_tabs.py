"""Exercise Chromium tab capture with Electron, an isolated display and PyAV."""
import asyncio
import os
from pathlib import Path
import statistics
import time
from unittest.mock import patch

import av
from window_surface import BrowserSurface


async def run():
    source = BrowserSurface("browser")
    source.want_video = True
    urls = asyncio.Queue()
    loop = asyncio.get_running_loop()

    def open_picker(url):
        loop.call_soon_threadsafe(urls.put_nowait, url)
        return True

    with patch("webbrowser.open_new_tab", open_picker):
        start = asyncio.create_task(source.start())
        proc = await asyncio.create_subprocess_exec(
            os.environ.get("ELECTRON", "electron"), "--disable-gpu",
            str(Path(__file__).with_suffix(".cjs")), await asyncio.wait_for(urls.get(), 3),
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
        try:
            await asyncio.wait_for(start, 15)
            assert source.video
            width, height = (1280, 720) if os.getenv("ORBIX_TEST_1080") == "1" else (960, 540)
            decoder = av.CodecContext.create("vp8", "r")
            # Hold the other tab in front, then stress rapid focus changes.
            for switches, frames in [(2, 1026), (2052, 1)]:
                intervals = []
                markers = set()
                last = time.monotonic()
                for n in range(switches):
                    proc.stdin.write(b"s")
                    assert await asyncio.wait_for(proc.stdout.readline(), 4) == b"switched\n"
                    for i in range(frames):
                        packet = await source.next_frame()
                        assert packet, "Animation stalled"
                        frame, = decoder.decode(av.Packet(packet))
                        assert (frame.width, frame.height) == (width, height)
                        y = frame.planes[0]
                        pixels = memoryview(y)
                        # Red luma is around 81. The other page is blue, around 41.
                        assert 60 < pixels[350 * y.line_size + 140] < 105
                        markers.add(bytes(pixels[50 * y.line_size:50 * y.line_size + width:16]))
                        now = time.monotonic()
                        intervals.append(1000 * (now - last))
                        last = now
                    if frames > 1:
                        assert len(markers) > 10, "Frozen tab"
                        markers.clear()
                if frames == 1:
                    assert len(markers) > 10
                print(switches, "switches,", len(intervals), "frames, %.1f fps, p95 %.1f ms" %
                      (1000 / statistics.mean(intervals), statistics.quantiles(intervals, n=20)[18]), flush=True)
            proc.stdin.write(b"x")
            async with asyncio.timeout(5):
                while not source.closed:
                    await asyncio.sleep(.02)
        finally:
            proc.stdin.close()
            start.cancel()
            await asyncio.gather(start, return_exceptions=True)
            await source.close()
            try:
                await asyncio.wait_for(proc.wait(), 4)
            except TimeoutError:
                proc.kill()
                await proc.wait()


if __name__ == "__main__":
    asyncio.run(run())
