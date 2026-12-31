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
    source.want_video = "--vp8" in sys.argv and profile != "sharp"
    if source.want_video:
        import av
        decoder = av.CodecContext.create("vp8", "r")
    bus = Mock(connected=True, call=AsyncMock())
    source.properties = AsyncMock(return_value={"AvailableSourceTypes": Variant("u", 3)})
    launch = asyncio.create_subprocess_exec

    pattern = ["pattern=smpte75", "horizontal-speed=3"] if "--bars" in sys.argv else ["pattern=ball"]

    ratio = ",pixel-aspect-ratio=1/2147483647" if "--overflow" in sys.argv else ""
    attempts = 0
    gpu = "--gl" in sys.argv
    fallback = "--compat" in sys.argv and not gpu

    async def pipeline(*args, **options):
        nonlocal attempts
        attempts += 1
        assert args[2] == "pipewiresrc" and args[4] == "path=51"
        if gpu:
            # Feed actual GL memory to every attempt. Only the GL path can download it.
            offset = args.index("!")
            return await launch(*args[:2], "videotestsrc", "is-live=true", *pattern, "!",
                                f"video/x-raw,format=RGBA,width={width},height={height},framerate=60/1{ratio}",
                                "!", "glupload", "!", "video/x-raw(memory:GLMemory),format=RGBA",
                                "!", "identity", *args[offset:], **options)
        if fallback and attempts == 1:
            # Exercise a real negotiation failure before the compatibility path.
            return await launch(*args[:2], "videotestsrc", "num-buffers=1", "!",
                                "audio/x-raw", "!", "fakesink", **options)
        if fallback:
            assert "use-bufferpool=false" in args
        return await launch(*args[:2], "videotestsrc", "is-live=true", *pattern, "!",
                            f"video/x-raw,format=BGRx,width={width},height={height},framerate=60/1{ratio}", "!", "identity",
                            *args[args.index("!"):], **options)

    async def request(interface, member, args, options):
        assert interface == CAST
        if member == "CreateSession":
            return {"session_handle": Variant("s", "/test")}
        if member == "SelectSources":
            assert options == {"types": Variant("u", 2), "multiple": Variant("b", False)}
            return {}
        assert member == "Start"
        info = {"source_type": Variant("u", 2), "size": Variant("(ii)", [width, height])}
        return {"streams": Variant("a(ua{sv})", [[51, info]])}

    source.request = request

    async def remote(interface, method, *args, **kwargs):
        if method == "OpenPipeWireRemote":
            return SimpleNamespace(body=[0], unix_fds=[os.open(os.devnull, os.O_RDONLY)])
        assert method == "Close"

    source.call = remote
    stamps = []
    with patch("portal.MessageBus") as factory, patch("asyncio.create_subprocess_exec", pipeline):
        factory.return_value.connect = AsyncMock(return_value=bus)
        try:
            await asyncio.wait_for(source.start(), 14)
            assert attempts == (3 if gpu else 2 if fallback else 1)
            assert bool(source.video) == source.want_video
            for i in range(1026 if source.want_video else 684):
                frame = await source.next_frame()
                stamps.append(time.monotonic())
                if source.want_video:
                    img, = decoder.decode(av.Packet(frame))
                else:
                    img = Image.open(io.BytesIO(frame))
                    img.verify()
                assert abs(img.width * height - img.height * width) <= 2 * max(width, height), (img.width, img.height)
                assert max(img.width, img.height) <= PROFILES[profile][0]
                if i == 0:
                    print(profile, (width, height), "to", (img.width, img.height), flush=True)
            gaps = [(b-a)*1000 for a,b in zip(stamps, stamps[1:])]
            print(f"{len(stamps)} frames, {1000/statistics.mean(gaps):.1f} fps, "
                  f"p95 interval {statistics.quantiles(gaps,n=20)[18]:.1f} ms", flush=True)
        finally:
            process = source.process
            await source.close()
    assert process.returncode is not None



async def stalled():
    # Use a real pipewiresrc with a descriptor that can never produce video.
    from portal import WINDOW_ERRORS, window_stream

    for serial in (False, True):
        source = Portal(False)
        source.window_quality = "smooth"
        source.bus = SimpleNamespace(connected=True, disconnect=lambda: None)
        info = {"source_type": Variant("u", 2)}
        if serial:
            info["pipewire-serial"] = Variant("t", 2**40)
        source.node, filters = window_stream([(51, info)], "smooth")
        attempts = []

        async def remote(interface, method, *args):
            assert method == "OpenPipeWireRemote"
            attempts.append(method)
            return SimpleNamespace(body=[0], unix_fds=[os.open(os.devnull, os.O_RDONLY)])

        source.call = remote
        try:
            await asyncio.wait_for(source.open_window(info, filters), 14)
        except RuntimeError as error:
            assert str(error) in (WINDOW_ERRORS["timeout"], WINDOW_ERRORS["node"]), error
            assert len(attempts) == 2 and source.latest is None
            print("serial" if serial else "node", str(error), flush=True)
        else:
            raise AssertionError("Unexpected frame from a stalled remote")
        finally:
            await source.close()
        assert source.process is source.pump is source.errors is None


async def main():
    if "--stalled" in sys.argv:
        await stalled()
        return
    await run("smooth", 1920, 1080)
    if "--vp8" not in sys.argv:
        await run("sharp", 1080, 2160)
    await run("light", 800, 600)


if __name__ == "__main__":
    asyncio.run(main())
