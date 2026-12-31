"""Replay window startup faults against the real capture lifecycle."""
import asyncio
import os
from types import SimpleNamespace
from unittest.mock import patch

from dbus_next import Variant
import portal


class Process:
    def __init__(self):
        self.stdout = asyncio.StreamReader(limit=512)
        self.stderr = asyncio.StreamReader()
        self.killed = self.drained = False

    def kill(self):
        self.killed = True

    async def communicate(self):
        self.drained = True

    def fail(self, reason):
        if reason == "large":
            self.stdout.feed_data(b"x" * 600)
        elif reason == "invalid":
            self.stdout.feed_data(b"bad\xff\xd9")
        elif reason != "timeout":
            self.stderr.feed_data(b"private path" * 1000 + reason.encode())
            self.stderr.feed_eof()
            self.stdout.feed_eof()


async def exercise(index, mode, serial, fault, outcome, gpu=False):
    source = portal.Portal(False)
    source.window_quality = mode
    source.want_video = fault == 'no element "vp8enc"'
    source.session = "/approved"
    source.bus = SimpleNamespace(connected=True, disconnect=lambda: None)
    info = {"source_type": Variant("u", 2)}
    if index % 5:
        info["size"] = Variant("(ii)", [301 + index, 1901 - index % 1500])
    if serial:
        info["pipewire-serial"] = Variant("t", 2**40 + index)
    source.node, filters = portal.window_stream([(index, info)], mode)
    processes = []
    fds = []
    frame = b"\xff\xd8" + str(index).encode() + b"\xff\xd9"

    async def remote(interface, method, signature="", args=None, **extra):
        if method == "Close":
            assert extra["path"] == "/approved"
            return
        assert interface == portal.CAST and method == "OpenPipeWireRemote" and args == ["/approved", {}]
        fd = os.open(os.devnull, os.O_RDONLY)
        fds.append(fd)
        return SimpleNamespace(body=[0], unix_fds=[fd])

    async def launch(*args, **options):
        assert args[2:5] == ("pipewiresrc", f"fd={fds[-1]}",
               f"target-object={2**40 + index}" if serial else f"path={index}")
        assert options["pass_fds"] == (fds[-1],)
        for flag in ("dont-reconnect", "dont-fallback", "dont-move"):
            assert f"node.{flag}=(boolean)true" in args[5]
        assert "node.follow-default-target=(boolean)false" in args[5]
        assert "max-size-buffers=1" in args and "leaky=downstream" in args
        process = Process()
        if processes:
            assert processes[-1].drained and processes[-1].killed
            if len(processes) == 1:
                if source.want_video:
                    assert "jpegenc" in args and "vp8enc" not in args and "use-bufferpool=false" not in args
                else:
                    assert "use-bufferpool=false" in args and "videoscale" in args
                if fault == "large":
                    assert "quality=60" in args
            else:
                assert len(processes) == 2 and gpu
                assert options["env"]["GST_GL_PLATFORM"] == "egl"
                assert args.index("glupload") < args.index("glcolorconvert") < args.index("gldownload")
                assert args.index("gldownload") < args.index("jpegenc")
                assert f"quality={portal.PROFILES[mode][3]}" in args
            if gpu and len(processes) == 1:
                process.fail("not-negotiated")
            elif outcome == "success":
                process.stdout.feed_data(frame)
            else:
                process.fail(outcome)
        elif fault == "closed":
            source.signal(SimpleNamespace(message_type=portal.MessageType.SIGNAL,
                                          interface=portal.SESSION, path=source.session, member="Closed"))
        else:
            if source.want_video:
                assert "vp8enc" in args and "jpegenc" not in args
            process.fail(fault)
        processes.append(process)
        return process

    source.call = remote
    with patch("portal.asyncio.create_subprocess_exec", launch):
        try:
            await source.open_window(info, filters)
            assert outcome == "success" and len(processes) == (3 if gpu else 2)
            assert await source.next_frame() == frame
            next_frame = b"\xff\xd8next\xff\xd9"
            source.process.stdout.feed_data(frame + next_frame)
            assert await source.next_frame() == next_frame
        except RuntimeError as error:
            expected = {"permission denied": "permission", 'no element "jpegenc"': "missing",
                        "not-negotiated": "format", "target not found": "node", "timeout": "timeout"}
            expected.update({'no element "glupload"': "gl_missing", "EGL_NOT_INITIALIZED": "gl_context"})
            if outcome == "closed":
                assert "Desktop closed" in str(error) and len(processes) == 1
            else:
                assert str(error) == portal.WINDOW_ERRORS[expected[outcome]], error
                assert "private" not in str(error)
                attempts = 1 if expected[outcome] in ("missing", "permission") else 2
                assert len(processes) == (3 if gpu else attempts)
        finally:
            await source.close()
        assert all(p.killed and p.drained for p in processes)
        assert source.errors is source.pump is source.process is None
        for fd in fds:
            try:
                os.fstat(fd)
            except OSError:
                continue
            raise AssertionError("Leaked portal descriptor")


async def main():
    with patch.object(portal, "WINDOW_RETRY_DELAY", 0):
        for i in range(1, 2053):
            await exercise(i, tuple(portal.PROFILES)[i % 3], i % 2,
                           ("large", "invalid", "not-negotiated", "failed to connect", "exit")[i % 5],
                           "success")
        print("2052 simulated window startup recoveries passed", flush=True)
        for i in range(1, 2053):
            await exercise(i, ("light", "smooth")[i % 2], (i // 2) % 2, 'no element "vp8enc"', "success")
        print("2052 VP8 to JPEG fallbacks on the original target passed", flush=True)
        for i in range(1, 2053):
            reason = ("permission denied", 'no element "jpegenc"', "not-negotiated", "target not found")[i % 4]
            await exercise(i, tuple(portal.PROFILES)[i % 3], (i // 4) % 2, reason, reason,
                           gpu=reason == "not-negotiated")
        for i in range(1, 2053):
            profile = tuple(portal.PROFILES)[i % 3]
            await exercise(i, profile, i % 2, "not-negotiated", "success", gpu=True)
            failure = ('no element "glupload"', "EGL_NOT_INITIALIZED", "permission denied",
                       "not-negotiated")[i % 4]
            await exercise(i, profile, (i // 4) % 2, "could not link", failure, gpu=True)
        print("2052 GL recoveries and 2052 GL failure sequences passed", flush=True)
        with patch.object(portal, "WINDOW_FIRST_FRAME", .05):
            await exercise(2053, "smooth", True, "timeout", "timeout")
        await exercise(2054, "sharp", False, "closed", "closed")
        print("2054 simulated rejection, timeout and cleanup cases passed")


if __name__ == "__main__":
    asyncio.run(main())
