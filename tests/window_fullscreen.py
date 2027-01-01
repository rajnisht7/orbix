"""Exercise fullscreen transitions with Electron, an isolated display and PyAV."""
import asyncio
import json
import os
from pathlib import Path
import statistics
import subprocess
import tempfile
import time
from unittest.mock import patch

import av
from window_surface import BrowserSurface


async def run(clip):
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
            env=dict(os.environ, ORBIX_TEST_VIDEO=str(clip)),
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
        try:
            await asyncio.wait_for(start, 15)
            assert source.video
            decoder = av.CodecContext.create("vp8", "r")
            count = int(os.getenv("ORBIX_PHASE_FRAMES", "420"))
            previous = original = None
            for stage in range(1 + 2 * int(os.getenv("ORBIX_CYCLES", "2"))):
                proc.stdin.write(b"f" if stage else b"s")
                gaps, sizes, changes = [], [], []
                pictures = set()
                last = time.monotonic()
                for i in range(count):
                    packet = await source.next_frame()
                    assert packet, "Video stopped"
                    frame, = decoder.decode(av.Packet(packet))
                    size = frame.width, frame.height
                    if size != previous:
                        changes.append((i, size))
                        previous = size
                    pictures.add(bytes(memoryview(frame.planes[0])[::1024]))
                    sizes.append(len(packet))
                    now = time.monotonic()
                    gaps.append(1000 * (now - last))
                    last = now
                state = json.loads(await asyncio.wait_for(proc.stdout.readline(), 5))
                assert state == {"full": stage % 2 == 1, "playing": True}, state
                assert len(pictures) >= 10, "Frozen playback"
                if stage == 0:
                    original = size
                elif stage % 2 == 1:
                    assert size != original and 0 < min(size) <= max(size) <= 1280, changes
                else:
                    assert size == original, changes
                print(stage, changes[:10], len(changes), "%.1f fps, p95 %.1f ms, max %.1f ms, %.2f Mbps" %
                      (1000 / statistics.mean(gaps), statistics.quantiles(gaps, n=20)[18],
                       max(gaps), sum(sizes) * .008 / sum(gaps)), flush=True)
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
    with tempfile.TemporaryDirectory() as folder:
        clip = Path(folder) / "video.webm"
        subprocess.run([
            "ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=60",
            "-t", "4", "-an", "-c:v", "libvpx", "-deadline", "realtime", "-cpu-used", "12",
            "-threads", "4", "-b:v", "6M", str(clip)
        ], check=True)
        asyncio.run(run(clip))
