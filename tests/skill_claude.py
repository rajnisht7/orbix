"""Exercise Claude Code against a local Messages fixture and a read-only desktop."""
import asyncio
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from threading import Thread
from unittest.mock import AsyncMock, Mock

from server import Host

ROOT = Path(__file__).resolve().parents[1]
SKILL = Path(".agents/skills/orbix")
PREFIX = "mcp__orbix__orbix_"
PROMPT = "Laptop ki volume batao"
CALLS = [("discover", {}), ("prepare", {"steps": [{"action": "volume", "value": "10"}]})]


class Messages(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path.split("?")[0] != "/v1/messages":
            self.send_error(404)
            return
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        turn = len(self.server.requests)
        self.server.requests.append(request)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()

        def event(kind, **fields):
            data = json.dumps(dict(type=kind, **fields))
            self.wfile.write(f"event: {kind}\ndata: {data}\n\n".encode())

        event("message_start", message=dict(
            id=f"msg_{turn}", type="message", role="assistant", content=[], model=request["model"],
            stop_reason=None, stop_sequence=None, usage=dict(input_tokens=10, output_tokens=1)))
        if turn < len(CALLS):
            name, args = CALLS[turn]
            block = dict(type="tool_use", name=PREFIX + name, input={}, id=f"toolu_{turn}")
            delta = dict(type="input_json_delta", partial_json=json.dumps(args))
            reason = "tool_use"
        else:
            block, delta = dict(type="text", text=""), dict(type="text_delta", text="Done")
            reason = "end_turn"
        event("content_block_start", index=0, content_block=block)
        event("content_block_delta", index=0, delta=delta)
        event("content_block_stop", index=0)
        event("message_delta", delta=dict(stop_reason=reason, stop_sequence=None), usage=dict(output_tokens=10))
        event("message_stop")


def exercise(home, port):
    project = home / "Orbix checkout"
    shutil.copytree(ROOT / SKILL, project / SKILL, ignore=shutil.ignore_patterns("__pycache__"))
    alias = Path(".claude/skills/orbix")
    (project / alias.parent).mkdir(parents=True)
    (project / alias).symlink_to((ROOT / alias).readlink())
    env = dict(HOME=str(home), PATH=os.environ["PATH"], CLAUDE_CONFIG_DIR=str(home / ".claude"),
               CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1", ENABLE_TOOL_SEARCH="false",
               ANTHROPIC_API_KEY="fixture", ANTHROPIC_BASE_URL=f"http://127.0.0.1:{port}")

    def cli(*args):
        return subprocess.check_output(["claude", *args], env=env, cwd=project, timeout=35, text=True)

    script = project / SKILL / "scripts/orbix_mcp.py"
    cli("mcp", "add", "--transport", "stdio", "--scope", "local", "orbix", "--", sys.executable, "-I", script)
    try:
        result = cli("-p", "/orbix " + PROMPT, "--no-session-persistence", "--max-turns", "3",
                     "--tools", "", "--allowedTools", *(PREFIX + name for name, _ in CALLS))
        assert "Done" in result, result
    finally:
        cli("mcp", "remove", "--scope", "local", "orbix")


async def run(home):
    controls, approve = Mock(), AsyncMock(return_value=False)
    controls.state.return_value = {"volume": 37}
    host = Host(home / ".config/orbix", controls, None)
    host.devices["phone"] = "Test"
    host.set_agent("phone", True)
    host.media.mpris.discover = AsyncMock(return_value=[])
    try:
        await host.skill.start("phone", False, approve)
        with HTTPServer(("127.0.0.1", 0), Messages) as api:
            api.requests = []
            thread = Thread(target=api.serve_forever, daemon=True)
            thread.start()
            try:
                await asyncio.to_thread(exercise, home, api.server_port)
            finally:
                api.shutdown()
                thread.join()
        first, second, third = api.requests
        instructions = str(first["messages"])
        assert PROMPT in instructions and "references/workflows.md" in instructions
        tools = {tool["name"] for tool in first["tools"] if tool["name"].startswith(PREFIX)}
        expected = {"discover", "observe", "routines", "prepare", "prepare_routine", "prepare_alert",
                    "run", "result", "cancel", "screenshot", "page", "page_input"}
        assert tools == {PREFIX + name for name in expected}, tools
        reading = second["messages"][-1]["content"][0]
        assert reading["tool_use_id"] == "toolu_0", reading
        data = json.loads(reading["content"])
        assert data["mode"] == "read-only" and data["readings"]["volume"] == 37, data
        denied = third["messages"][-1]["content"][0]
        assert denied["tool_use_id"] == "toolu_1" and denied["is_error"]
        assert "Read-only MCP session" in str(denied), denied
        controls.apply.assert_not_called()
        approve.assert_not_called()
    finally:
        host.close()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Enable assertions")
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(run(Path(folder)))
    print("Claude Code loaded /orbix, found 12 tools, read volume and received a read-only refusal")
