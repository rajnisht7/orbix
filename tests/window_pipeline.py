"""Use real scaling, JPEG, pacing and frame reads with a synthetic PipeWire source."""
import asyncio
import io
import os
import statistics
import sys
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from dbus_next import Variant
from PIL import Image
from portal import CAST, Portal, PROFILES


async def run(profile, width, height):
    source = Portal(False)
    source.window_quality = profile
    bus = Mock(connected=True, call=AsyncMock())
    source.properties = AsyncMock(return_value={"AvailableSourceTypes": Variant("u", 3)})
    launch = asyncio.create_subprocess_exec

    pattern = ["pattern=smpte75", "horizontal-speed=3"] if "--bars" in sys.argv else ["pattern=ball"]

    async def pipeline(*args, **options):
        assert args[2] == "pipewiresrc" and args[4] == "path=51"
        return await launch(*args[:2], "videotestsrc", "is-live=true", *pattern, "!",
                            f"video/x-raw,width={width},height={height},framerate=60/1",
                            *args[5:], **options)

    async def request(interface, member, args, options):
        assert interface == CAST
        if member == "CreateSession":
            return {"session_handle": Variant("s", "/test")}
        if member == "SelectSources":
            assert options == {"types": Variant("u", 2), "multiple": Variant("b", False)}
            return {}
        assert member == "Start"
        return {"streams": Variant("a(ua{sv})", [[51, {"source_type": Variant("u", 2)}]])}

    source.request = request
    source.call = AsyncMock(return_value=SimpleNamespace(body=[0], unix_fds=[os.open(os.devnull, os.O_RDONLY)]))
    stamps = []
    with patch("portal.MessageBus") as factory, patch("asyncio.create_subprocess_exec", pipeline):
        factory.return_value.connect = AsyncMock(return_value=bus)
        try:
            await asyncio.wait_for(source.start(), 8)
            for i in range(684):
                frame = await source.next_frame()
                stamps.append(time.monotonic())
                img = Image.open(io.BytesIO(frame))
                img.verify()
                assert max(img.size) <= PROFILES[profile][0]
                if i == 0:
                    print(profile, (width, height), "to", img.size, flush=True)
            gaps = [(b-a)*1000 for a,b in zip(stamps, stamps[1:])]
            print(f"{len(stamps)} frames, {1000/statistics.mean(gaps):.1f} fps, "
                  f"p95 interval {statistics.quantiles(gaps,n=20)[18]:.1f} ms", flush=True)
        finally:
            await source.close()
    assert source.process.returncode is not None


async def main():
    await run("smooth", 1920, 1080)
    await run("sharp", 1080, 2160)
    await run("light", 800, 600)


if __name__ == "__main__":
    asyncio.run(main())
