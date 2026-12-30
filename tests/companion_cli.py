"""Optional real CLI smoke test using isolated homes and local SSE responses."""

import asyncio
import json
import os
import tempfile
from pathlib import Path
from companion import Companion
from types import SimpleNamespace as NS


async def main():
    with tempfile.TemporaryDirectory() as folder:
        path = os.environ["PATH"]
        os.environ.clear()
        os.environ.update(
            PATH=path,
            HOME=folder,
            CODEX_HOME=folder,
            CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",
            ANTHROPIC_API_KEY="local-fixture",
            OPENAI_API_KEY="local-fixture",
        )

        async def handler(r, w):
            header = await r.readuntil(b"\r\n\r\n")
            for line in header.splitlines():
                if line.lower().startswith(b"content-length:"):
                    await r.readexactly(int(line.split(b":")[1]))
            if b"/messages" in header:
                data = [
                    dict(
                        type="message_start",
                        message=dict(
                            id="msg_101",
                            type="message",
                            role="assistant",
                            model="claude-sonnet-4-6",
                            usage=dict(input_tokens=10, output_tokens=1),
                            content=[],
                            stop_reason=None,
                        ),
                    ),
                    dict(type="content_block_start", index=0, content_block=dict(type="text", text="")),
                    dict(
                        type="content_block_delta",
                        index=0,
                        delta=dict(type="text_delta", text="Hello Orbix"),
                    ),
                    dict(type="content_block_stop", index=0),
                    dict(
                        type="message_delta",
                        delta=dict(stop_reason="end_turn", stop_sequence=None),
                        usage=dict(output_tokens=5),
                    ),
                    dict(type="message_stop"),
                ]
            else:
                item = dict(
                    id="msg_1",
                    type="message",
                    role="assistant",
                    content=[dict(type="output_text", text="Hello Orbix")],
                )
                data = [
                    dict(type="response.created", response=dict(id="r1", status="in_progress")),
                    dict(type="response.output_item.added", item={**item, "content": []}),
                    dict(type="response.output_text.delta", delta="Hello Orbix"),
                    dict(type="response.output_item.done", item=item),
                    dict(
                        type="response.completed",
                        response=dict(id="r1", status="completed", output=[item]),
                    ),
                ]
            body = "".join(
                "event: " + d["type"] + "\ndata: " + json.dumps(d) + "\n\n" for d in data
            ).encode()
            w.write(
                b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nConnection: close\r\nContent-Length: "
                + str(len(body)).encode()
                + b"\r\n\r\n"
                + body
            )
            await w.drain()
            await asyncio.sleep(0.2)
            w.close()

        hub = Companion(NS(devices=["a"], agents=["a"], notifications=NS(sessions={}, enabled=set())))
        async with await asyncio.start_server(handler, "127.0.0.1", 0) as server:
            url = f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}"
            os.environ.update(ANTHROPIC_BASE_URL=url, OPENAI_BASE_URL=url + "/v1")
            Path(folder, "config.toml").write_text(
                'model_provider = "fixture"\nmodel = "gpt-5"\n[model_providers.fixture]\n'
                f'name="Fixture"\nbase_url="{url}/v1"\nwire_api="responses"\n'
            )

            for engine in ("Codex", "Claude Code"):
                s = hub.share("a", engine, folder)
                try:
                    for turn in range(2):
                        s.command(dict(op="send", text="Say hello", revision=s.revision))
                        async with asyncio.timeout(30):
                            while s.state == "Running":
                                await asyncio.sleep(0.05)
                        assert s.state == "Completed", s.detail()
                        assert s.detail()["log"].count("Hello Orbix") == turn + 1
                    print(engine, "initial turn and follow-up passed")
                finally:
                    s.stop()
                    await asyncio.gather(s.job, return_exceptions=True)


if __name__ == "__main__":
    asyncio.run(main())
