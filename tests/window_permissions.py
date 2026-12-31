"""Repeat saved approval, revocation and isolation with two simulated phones."""
import asyncio
import tempfile
from pathlib import Path
from unittest.mock import patch
from server import Host
from portal import Portal


class Client:
    def get_extra_info(self, name):
        return ("127.0.0.1", 42)

    def is_closing(self):
        return False


async def run(root):
    host = Host(root, None, None)
    host.save({"one": "Phone", "two": "Phone"})
    host.sessions = {Client(): key for key in host.devices}
    replies = asyncio.Queue()
    calls = []

    async def answer(*args):
        calls.append(args[-1])
        return "remember" if len(calls) == 1 else False

    async def send(writer, reply):
        replies.put_nowait(reply)

    async def start(source):
        assert source.control is False and source.restore_path is None

    async def wait(*args):
        await asyncio.Future()

    def connect(owner, profile):
        return asyncio.create_task(host.mirror.serve(
            host, owner, asyncio.StreamReader(), Client(), wait, send,
            live=True, grants=host.approvals.get(owner, ()), window=profile))

    host.mirror.approve = answer
    with patch.object(Portal, "start", start):
        for n in range(2052):
            calls.clear()
            owner, other = ("one", "two") if n % 2 else ("two", "one")
            profile = ("light", "smooth", "sharp")[n % 3]
            initial = {"mirror", "control"} if n % 5 else {"listen"}
            host.set_approvals(owner, initial)
            for attempt in range(2):
                task = connect(owner, profile)
                assert await replies.get() == dict(live=True, control=False, window=profile)
                assert calls == ["window"]
                assert host.load_approvals()[owner] == initial | {"window"}
                if attempt:
                    host.set_approvals(owner, initial)
                else:
                    host.mirror.stop()
                await asyncio.gather(task, return_exceptions=True)
                assert task.cancelled() and not host.mirror.task
            for key in (owner, other):
                await connect(key, profile)
                assert "declined" in (await replies.get())["error"]
            assert calls == ["window"] * 3
            host.set_approvals(owner, ())
        assert not host.load_approvals()
    host.sessions.clear()
    host.close()
    print("2052 two-phone approval, restart-state readback, revoke and denial sequences passed")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        asyncio.run(asyncio.wait_for(run(Path(root)), 90))
