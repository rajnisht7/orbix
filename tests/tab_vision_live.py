"""Exercise the scoped visual channel against a disposable Chromium page."""
import asyncio
import hashlib
import os
from pathlib import Path
import secrets
import tempfile
from unittest.mock import patch

from server import Host


async def run(folder):
    host = Host(folder, None, None)
    token = secrets.token_urlsafe(32)
    owner = hashlib.sha256(token.encode()).hexdigest()
    host.save({owner: "Test"})
    host.set_apps(owner, True)
    host.set_agent(owner, True)
    approvals = []

    async def approve(name, ip, scope):
        approvals.append(scope)
        return scope == "tab"

    host.mirror.approve = approve
    thread = "a" * 32
    tabs = host.tasks.private_tabs
    await tabs.visit(owner, thread, "chromium|private|home|-", False, lambda: True)
    tab = tabs.tabs[owner, thread]
    try:
        html = """<body style="margin:0"><input style="width:100%;height:100%;font-size:60px"
            onmousedown="window.start=event.clientX"
            onmouseup="if(event.clientX-window.start>100 &amp;&amp; this.style.background=='red'){
                document.title+=' dragged';this.style.background='green'}"
            onkeydown="if(event.key=='Enter') {document.title=this.value; this.style.background='red'}">"""
        from urllib.parse import quote
        await tab.navigate("data:text/html," + quote(html), lambda: True)
        server = await asyncio.start_server(host.handle, "127.0.0.1", 0, ssl=host.context)
        async with server, asyncio.timeout(35):
            port = server.sockets[0].getsockname()[1]
            address = f"deskpilot1|127.0.0.1|{port}|{host.pin}|{token}"
            with patch("mirror.screen", side_effect=AssertionError("Desktop capture")) as desktop:
                proc = await asyncio.create_subprocess_exec(
                    "java", "-ea", "-cp", os.environ["PROBE_CP"], "dev.deskpilot.remote.ProviderCheck", "tab",
                    stdin=asyncio.subprocess.PIPE)
                await proc.communicate((address + "\n").encode())
                assert proc.returncode == 0
                desktop.assert_not_called()
            assert approvals == ["tab"]
            info = await tab.call("Target.getTargetInfo", targetId=tab.target)
            assert info["targetInfo"]["title"] == "Test 42 dragged"
            print("Scoped page click, text, Enter, drag and verification over TLS passed")
    finally:
        host.close()
        await tab.cleanup


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(run(Path(tmp)))
