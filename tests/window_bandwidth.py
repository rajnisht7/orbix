"""Measure encoded payloads and replay them over deterministic link traces."""
from collections import deque
import random
import statistics
import subprocess
import tempfile
from pathlib import Path

from window_video import encoder


def samples(count):
    # Use a common source with no leaky queues so the encoders see the same frames.
    with tempfile.TemporaryDirectory() as root:
        paths = [Path(root) / name for name in ("jpeg", "vp8")]
        args = ["gst-launch-1.0", "-q", "videotestsrc", f"num-buffers={count}", "pattern=smpte",
                "horizontal-speed=4", "!", "video/x-raw,format=I420,width=1280,height=720,framerate=60/1",
                "!", "tee", "name=t"]
        for path, filters in zip(paths, [["jpegenc", "quality=72"], encoder(["jpegenc"], "smooth")]):
            if "multipartmux" in filters:
                filters = filters[:filters.index("multipartmux") - 1]
            args.extend(["t.", "!", "queue", "!", *filters, "!", "multipartmux", "boundary=orbix",
                         "!", "filesink", "location=" + str(path)])
        subprocess.run(args, check=True, timeout=90)
        for path in paths:
            sizes = []
            with path.open("rb") as data:
                while data.readline():
                    assert data.readline().startswith(b"Content-Type:")
                    length = int(data.readline().split(b":")[1])
                    assert data.readline() == b"\r\n"
                    assert len(data.read(length)) == length
                    assert data.read(2) == b"\r\n"
                    sizes.append(length)
            assert len(sizes) == count, len(sizes)
            yield sizes


def replay(sizes, rate, delay, seed, prefetched):
    rng = random.Random(seed)
    # Two unacknowledged frames. Account for one extra ordered VP8 frame at the sender.
    credits = deque([0.0, 0.0])
    clock = sent = 0
    ages = []
    prior = 0
    for size in sizes:
        clock = max(clock, credits.popleft())
        capture = prior if prefetched else clock
        sent = max(sent, clock) + size * 8 / (1000 * rate * rng.uniform(.70, 1.25))
        ages.append(sent + delay - capture)
        credits.append(sent + 2 * delay + rng.random() * 2)
        prior = clock
        clock += 1000 / 60
    return statistics.quantiles(ages, n=20)[18]


if __name__ == "__main__":
    jpeg, video = samples(300)
    for trace in jpeg, video:
        print(round(statistics.mean(trace) * 60 * 8 / 1e6, 2), "Mbps at 60 fps")
    assert sum(video) < .5 * sum(jpeg)
    before, after = [], []
    for seed in range(2052):
        rate = 8 + seed % 13
        delay = 1 + (seed // 13) % 10
        before.append(replay(jpeg, rate, delay, seed, False))
        after.append(replay(video, rate, delay, seed, True))
    wins = sum(y < x for x, y in zip(before, after))
    print("2052 simulated links, median p95 frame age in ms (network model only)",
          round(statistics.median(before), 1), round(statistics.median(after), 1), "improved", wins)
    assert wins > 1850
