"""Phone supervision for local, explicitly shared coding sessions."""

import asyncio
from collections import deque
import json
import os
from pathlib import Path
import secrets
import shutil
import signal

from notifications import token


def clean(value, size=420):
    text = str(value)
    return text if len(text) <= size else text[:size] + "…"


def control_reply(key, value):
    return {
        "type": "control_response",
        "response": {"subtype": "success", "request_id": key, "response": value},
    }


class Session:
    def __init__(self, hub, owner, engine, folder, executable):
        self.hub, self.owner = hub, owner
        self.engine, self.folder, self.exe = engine, folder, executable
        self.project = folder.stat()
        self.id = secrets.token_hex(12)
        self.state = "Ready"
        self.revision = 0
        self.lines = deque(maxlen=40)
        self.pending = self.job = self.proc = self.thread = None
        self.diff = self.usage = ""
        self.prompts = asyncio.Queue(1)
        self.rpc = {}

    def record(self, text):
        self.lines.append(clean(text, 1800))
        self.revision += 1

    def alert(self):
        bridge = self.hub.host.notifications
        target = bridge.sessions.get(self.owner)
        if self.owner in bridge.enabled and target and self.hub.valid(self):
            target.emit(
                op="post",
                id=token(),
                app="Orbix Companion",
                title=self.engine,
                body=self.state,
                reply=False,
                actions={},
            )

    def snapshot(self):
        return dict(
            id=self.id,
            title=self.engine + " · " + clean(self.folder.name or "/", 64) + " · " + self.id[:4],
            state=self.state,
            revision=self.revision,
        )

    def detail(self):
        result = self.snapshot()
        result.update(log="\n".join(self.lines)[-2000:], diff=clean(self.diff, 1800), usage=self.usage)
        if self.pending:
            result.update(question=self.pending[0], ticket=self.pending[1], input=self.pending[2])
        while len(json.dumps(result)) > 15000:
            # Keep approvals intact even for long multilingual output.
            result["log"] = result["log"][500:]
            result["diff"] = result["diff"][:-400]
            if not result["log"] and not result["diff"]:
                break
        return result

    def command(self, msg):
        if msg.get("op") != "stop" and msg.get("revision") != self.revision:
            raise ValueError("Session changed. Check the latest status.")
        op = msg.get("op")
        if op == "stop":
            self.stop()
            return
        text = msg.get("text", "")
        if not isinstance(text, str) or len(text.encode()) > 2400 or "\0" in text:
            raise ValueError("Message too long or invalid")
        if op == "answer":
            if not self.pending or self.pending[1] != msg.get("ticket"):
                raise ValueError("Request expired")
            _, _, free, future = self.pending
            if free and not text.strip() or not free and text not in ("allow", "deny"):
                raise ValueError("Check your reply")
            if future.done():
                raise ValueError("Request expired")
            self.pending = None
            self.state = "Running"
            self.record("Answer sent" if free else "Decision: " + text)
            future.set_result(text)
        elif op == "send" and self.state in ("Ready", "Completed") and text.strip():
            self.state, self.diff, self.usage = "Running", "", ""
            self.record("You · " + text)
            if not self.job:
                self.job = asyncio.create_task(self.run())
                self.hub.jobs.add(self.job)
                self.job.add_done_callback(self.hub.jobs.discard)
            self.prompts.put_nowait(text)
        else:
            raise ValueError("Wait for the current turn or open a new session")

    def stop(self):
        if self.job and not self.job.done():
            if not self.job.cancelling():
                self.job.cancel()
        self.pending = None
        self.state = "Stopped"
        self.revision += 1

    async def ask(self, question, free=False):
        if not self.hub.valid(self) or self.state != "Running":
            raise RuntimeError("Session closed")
        if len(question.encode()) > 1600 or any(not c.isprintable() and c != "\n" for c in question):
            self.record("Request too large or unsafe to display. Declined.")
            return None
        answer = asyncio.get_running_loop().create_future()
        self.pending = (question, token(), free, answer)
        self.state = "Needs input"
        self.revision += 1
        self.alert()
        try:
            return await asyncio.wait_for(answer, 180)
        finally:
            self.pending = None

    async def write(self, obj):
        if not self.hub.valid(self) or self.state == "Stopped":
            raise RuntimeError("Session closed")
        self.proc.stdin.write(json.dumps(obj).encode() + b"\n")
        await self.proc.stdin.drain()

    async def rpc_call(self, method, params):
        key = token()
        self.rpc[key] = method
        await self.write(dict(id=key, method=method, params=params))

    async def prompt(self):
        text = await self.prompts.get()
        if self.engine == "Codex":
            await self.rpc_call(
                "turn/start",
                dict(threadId=self.thread, input=[{"type": "text", "text": text, "text_elements": []}]),
            )
        else:
            await self.write(
                dict(
                    type="user",
                    message={"role": "user", "content": text},
                    parent_tool_use_id=None,
                    session_id="",
                )
            )

    def complete(self, success):
        self.state = "Completed" if success else "Failed"
        self.revision += 1
        self.alert()

    async def codex(self, event):
        key, method = event.get("id"), event.get("method")
        p = event.get("params") or {}
        if key is not None and not method:
            called = self.rpc.pop(key, None)
            if "error" in event:
                raise RuntimeError("Codex rejected the request")
            if called == "initialize":
                await self.write({"method": "initialized"})
                await self.rpc_call(
                    "thread/start",
                    dict(
                        cwd=str(self.folder),
                        sandbox="workspace-write",
                        approvalPolicy="on-request",
                        ephemeral=True,
                    ),
                )
            elif called == "thread/start":
                self.thread = event["result"]["thread"]["id"]
                await self.prompt()
        elif key is not None:
            if method == "item/commandExecution/requestApproval":
                command = p.get("command")
                decision = None
                if (
                    command
                    and self.thread
                    and p.get("threadId") == self.thread
                    and not p.get("additionalPermissions")
                    and not p.get("networkApprovalContext")
                ):
                    decision = await self.ask(
                        "Run outside the sandbox?\n" + str(p.get("cwd")) + "\n" + command
                    )
                value = {"decision": "accept" if decision == "allow" else "decline"}
            elif method == "item/fileChange/requestApproval":
                value = {"decision": "decline"}
                self.record("Extra file access declined")
            elif method == "item/tool/requestUserInput":
                answers = {}
                for q in p["questions"]:
                    reply = await self.ask(
                        q["question"] + "\n" + "\n".join(o["label"] for o in q.get("options") or []), True
                    )
                    answers[q["id"]] = {"answers": [reply] if reply else []}
                value = {"answers": answers}
            else:
                await self.write(dict(id=key, error=dict(code=-32601, message="Unsupported request")))
                return
            await self.write(dict(id=key, result=value))
        elif method in ("item/started", "item/completed"):
            item = p["item"]
            kind = item["type"]
            if kind == "agentMessage" and method == "item/completed":
                self.record(item.get("text", ""))
            elif kind == "commandExecution":
                self.record(
                    f'{item.get("status")} · {item.get("command")}\n'
                    + (item.get("aggregatedOutput") or "")[-650:]
                )
            elif kind not in ("reasoning", "agentMessage", "userMessage"):
                self.record(method.split("/")[-1] + " · " + kind)
        elif method == "turn/diff/updated":
            self.diff = clean(p["diff"], 1800)
            self.revision += 1
        elif method == "thread/tokenUsage/updated":
            self.usage = clean(p["tokenUsage"]["total"].get("totalTokens", 0), 24) + " tokens"
            self.revision += 1
        elif method == "turn/completed":
            turn = p["turn"]
            if turn.get("error"):
                self.record(turn["error"].get("message", "Turn failed"))
            self.complete(turn["status"] == "completed")

    async def claude(self, event):
        kind = event.get("type")
        if kind == "control_request":
            req = event["request"]
            value = {"behavior": "deny", "message": "Not approved"}
            if req.get("subtype") == "can_use_tool":
                data, tool = req["input"], req["tool_name"]
                if tool == "AskUserQuestion":
                    answers = {}
                    for q in data["questions"]:
                        answer = await self.ask(
                            q["question"]
                            + "\n"
                            + "\n".join(opt["label"] for opt in q.get("options", [])),
                            True,
                        )
                        if not answer:
                            break
                        answers[q["question"]] = answer
                    else:
                        value = {"behavior": "allow", "updatedInput": dict(data, answers=answers)}
                elif (
                    await self.ask(tool + "\n" + json.dumps(data, ensure_ascii=False, indent=2))
                    == "allow"
                ):
                    value = {"behavior": "allow", "updatedInput": data}
            await self.write(control_reply(event["request_id"], value))
        elif kind in ("assistant", "user"):
            for block in event.get("message", {}).get("content", []):
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "text" and kind == "assistant":
                    self.record(block["text"])
                elif block.get("type") == "tool_use":
                    self.record(block["name"] + " · " + clean(block.get("input")))
                elif block.get("type") == "tool_result":
                    self.record("Tool · " + clean(block.get("content")))
        elif kind == "result":
            if event.get("result") and (not self.lines or event["result"] != self.lines[-1]):
                self.record(event["result"])
            self.usage = (
                "$%.4f" % event["total_cost_usd"] if event.get("total_cost_usd") is not None else ""
            )
            self.complete(event.get("subtype") == "success" and not event.get("is_error"))

    async def run(self):
        codex = self.engine == "Codex"
        args = (
            ["app-server"]
            if codex
            else [
                "-p",
                "--verbose",
                "--input-format",
                "stream-json",
                "--output-format",
                "stream-json",
                "--permission-mode",
                "default",
                "--permission-prompt-tool",
                "stdio",
            ]
        )
        try:
            if not os.path.samestat(self.project, self.folder.stat()):
                raise RuntimeError("Project directory changed")
            self.proc = await asyncio.create_subprocess_exec(
                self.exe,
                *args,
                cwd=self.folder,
                start_new_session=True,
                limit=4 << 20,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            if codex:
                await self.rpc_call("initialize", {"clientInfo": {"name": "orbix", "version": "1.0"}})
            else:
                await self.prompt()
            while self.hub.valid(self):
                if self.state == "Failed":
                    return
                if self.state == "Completed":
                    await self.prompt()
                line = await asyncio.wait_for(self.proc.stdout.readline(), 900)
                if not line:
                    raise RuntimeError("CLI exited")
                event = json.loads(line)
                await (self.codex(event) if codex else self.claude(event))
        except TimeoutError:
            self.record("Timed out waiting for a reply or CLI event.")
            self.complete(False)
        except Exception as error:
            self.record(
                f"{self.engine} stopped ({type(error).__name__}). Check CLI login and project trust on Linux."
            )
            self.complete(False)
        finally:
            self.pending = None
            if self.proc:
                try:
                    os.killpg(self.proc.pid, signal.SIGTERM)
                    await asyncio.wait_for(self.proc.communicate(), 2)
                except ProcessLookupError:
                    pass
                except TimeoutError:
                    try:
                        os.killpg(self.proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    await self.proc.communicate()


class Companion:
    def __init__(self, host):
        self.host = host
        self.sessions = {}
        self.jobs = set()

    def valid(self, session):
        return (
            self.sessions.get(session.id) is session
            and session.owner in self.host.devices
            and session.owner in self.host.agents
        )

    def share(self, owner, engine, folder):
        if owner not in self.host.agents or owner not in self.host.devices:
            raise ValueError("Enable Agent for this phone")
        if len(self.sessions) >= 4:
            raise ValueError("Close a shared project first")
        exe = shutil.which({"Codex": "codex", "Claude Code": "claude"}[engine])
        folder = Path(folder).resolve()
        if not exe or not folder.is_dir():
            raise ValueError("Check the project folder and CLI installation")
        session = Session(self, owner, engine, folder, str(Path(exe).absolute()))
        self.sessions[session.id] = session
        return session

    def close(self, owner=None):
        for item in list(self.sessions.values()):
            if owner is None or item.owner == owner:
                self.remove(item.id)

    def remove(self, key):
        self.sessions.pop(key).stop()

    def request(self, owner, msg):
        if owner not in self.host.agents or owner not in self.host.devices:
            raise ValueError("Enable Agent on Linux")
        if msg.get("op") == "list":
            return dict(rows=[s.snapshot() for s in self.sessions.values() if s.owner == owner])
        key = msg.get("id")
        item = self.sessions.get(key) if isinstance(key, str) else None
        if not item or item.owner != owner:
            raise ValueError("Session unavailable")
        if msg.get("op") != "get":
            item.command(msg)
        elif item.revision == msg.get("revision"):
            return dict(id=key, unchanged=True)
        return item.detail()
