"""Run with PROBE_CP, Chromium and FFmpeg. The page and video are local."""
import asyncio
import base64
import hashlib
import itertools
import json
import os
from pathlib import Path
import secrets
import subprocess
import tempfile
from unittest.mock import patch

from server import Host
from tab_screen import TabScreen
import page_media


def fixture():
    movie = subprocess.check_output(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i",
        "testsrc2=size=160x90:rate=12:duration=4", "-c:v", "libvpx", "-threads", "1", "-f", "webm", "-"])
    links = "".join(f'<ytd-video-renderer><a href="/watch?v=sampleid{i:03}">Video {i}</a></ytd-video-renderer>'
                    for i in range(1, 9))
    links = links.replace("</ytd-video-renderer>", '</ytd-video-renderer><ytd-video-renderer>'
                          '<a href="/watch?v=sampleid001">Duplicate</a></ytd-video-renderer>', 1)
    return ("""<style>ytd-video-renderer{display:block}</style><ytd-search><div id="primary">
        <ytd-ad-slot-renderer><ytd-video-renderer><a href="/watch?v=advert12345">Ad</a></ytd-video-renderer></ytd-ad-slot-renderer>
        <ytd-video-renderer><a href="/watch?v=popup123456" target="_blank">Popup</a></ytd-video-renderer>
        <ytd-video-renderer aria-hidden="true"><a href="/watch?v=hidden12345">Hidden</a></ytd-video-renderer>
        <ytd-video-renderer hidden style="display:none"><a href="/watch?v=hidden12345">Hidden</a></ytd-video-renderer>
        <ytd-video-renderer><a href="/shorts/no">Short</a></ytd-video-renderer>""" + links + """
        </div></ytd-search><div id="movie_player"><video muted src="data:video/webm;base64,"""
        + base64.b64encode(movie).decode() + """"></video></div><script>
        window.hits=[];window.down=0;
        if(location.pathname==='/shorts'){
          const player=document.querySelector('video');
          player.style='position:fixed;inset:0;width:100vw;height:100vh';player.loop=true;
          window.n=0;window.events=[];
          function change(delta){
            n+=delta;
            history.replaceState({},'', '/shorts/sampleid'+String(n).padStart(3,'0'));
            player.currentTime=0;player.play();
          }
          change(1);
          document.onkeydown=e=>{events.push(e.key);change(e.key==='ArrowDown'?1:-1)};
          document.onwheel=e=>{events.push(e.deltaY);change(Math.sign(e.deltaY))};
        }
        document.addEventListener('keydown',e=>{if(e.key==='ArrowDown')down++});
        document.addEventListener('click', e=>{
          e.preventDefault();hits.push(e.target.textContent);
          if (window.testing) return;
          history.pushState({},'',e.target.href);
          const v=document.querySelector('video');v.currentTime=0;v.play();
        });</script>""").encode()


def commands():
    numbers = 'first second third fourth fifth sixth seventh eighth'.split()
    for prefix, verb, i, item, suffix in itertools.product(
            ["", "now ", "please ", "bhai "], ["play", "click", "open", "select"], range(8),
            ["video", "YouTube video", "result", "clip"], [" on YouTube", " in the current tab",
            " currently opened on tmkoc searched tab", " from the current results"]):
        yield f"{prefix}{verb} the {numbers[i]} {item}{suffix}", i + 1


async def run(folder):
    html = fixture()
    async def respond(reader, writer):
        await reader.readuntil(b"\r\n\r\n")
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nConnection: close\r\n\r\n" + html)
        await writer.drain()
        writer.close()
    web = await asyncio.start_server(respond, "127.0.0.1", 0)
    origin = f"http://127.0.0.1:{web.sockets[0].getsockname()[1]}"
    host = Host(folder, None, None)
    token = secrets.token_urlsafe(32)
    owner = hashlib.sha256(token.encode()).hexdigest()
    host.save({owner: "Test"})
    host.set_apps(owner, True)
    host.set_agent(owner, True)
    host.set_approvals(owner, {"computer"})
    thread = "a" * 32
    tabs = host.tasks.private_tabs
    await tabs.visit(owner, thread, "chromium|private|home|-", False, lambda: True)
    tab = tabs.tabs[owner, thread]
    page = TabScreen(host, owner, thread)
    java = ["java", "-ea", "-cp", os.environ["PROBE_CP"]]
    async def js(code):
        async with tab.lock:
            return (await page.send("Runtime.evaluate", expression=code, returnByValue=True))["result"].get("value")
    try:
        await tab.navigate(origin + "/results", lambda: True)
        await page.start()
        for _ in range(50):
            if await js("Array.isArray(window.hits)"):
                break
            await asyncio.sleep(.1)
        assert await js("Array.isArray(window.hits)")
        target = await page.focus()
        assert (await page_media.evaluate(page, page_media.RESULTS.replace("INDEX", "1"),
                                          page.check, target, youtube=True))[1] is None
        with patch("page_media.youtube_page", lambda u: u.netloc == origin.split("//")[1]):
            server = await asyncio.start_server(host.handle, "127.0.0.1", 0, ssl=host.context)
            async with server:
                port = server.sockets[0].getsockname()[1]
                address = f"deskpilot1|127.0.0.1|{port}|{host.pin}|{token}"
                proc = await asyncio.create_subprocess_exec(*java, "dev.deskpilot.remote.PageMediaProbe",
                        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
                proc.stdin.write((address+"\n").encode())
                async def request(text, expected):
                    proc.stdin.write((text+"\n").encode())
                    await proc.stdin.drain()
                    reply = (await asyncio.wait_for(proc.stdout.readline(), 22)).decode().strip()
                    print(text, reply, flush=True)
                    assert expected in reply, reply
                    while host.mirror.task:
                        await asyncio.sleep(.01)
                await request("play the second youtube video", "Verified playback of video 2")
                assert await js("hits.join()") == "Video 2"
                await request("now play the third video currently opened on tmkoc searched tab", "Verified playback of video 3")
                await request("press down button as soon as the video playing video end", "Sent Down once")
                assert await js("down===1 && document.querySelector('video').ended")
                await request("press down when video ends", "No key sent")
                assert await js("down===1")
                await request("play the tenth video", "No link opened")
                assert await js("hits.join()") == "Video 2,Video 3"
                await js("document.querySelector('video').play();document.body.appendChild(document.createElement('input')).focus()")
                await request("press down when video ends", "No key sent")
                assert await js("down===1")
                await js("document.activeElement.blur();document.querySelector('video').pause()")
                await request("next short", "Open a YouTube Short")
                with patch("page_media.SHORTS", origin + "/shorts"):
                    await request("play shorts", "Verified Shorts playback")
                await request("key down press", "Verified a different Short")
                await request("next short", "Verified a different Short")
                await request("scroll down", "Verified a different Short")
                assert await js("n===4 && events.join()==='ArrowDown,ArrowDown,420'")
                await request("previous short", "Verified a different Short")
                await request("scroll up", "Verified a different Short")
                await request("press up", "Verified a different Short")
                assert await js("n===1 && events.slice(3).join()==='ArrowUp,-420,ArrowUp'")
                await js("document.body.appendChild(document.createElement('input')).focus()")
                await request("key down press", "No input sent")
                assert await js("events.length===6")
                for element in ("textarea", "select", "iframe", "div"):
                    await js(f"""(() => {{
                      const field = document.createElement('{element}');
                      if (field.tagName === 'DIV') field.contentEditable = 'true';
                      document.body.appendChild(field);
                      field.focus();
                    }})()""")
                    await request("scroll down", "No input sent")
                    assert await js("events.length===6")
                proc.stdin.close()
                assert await proc.wait() == 0
            await js("document.activeElement.blur();window.testing=true;hits=[]")
            target = await page.focus()
            cases = dict(commands())
            assert len(cases) == 2048
            raw = subprocess.check_output([*java,"dev.deskpilot.remote.ScreenGoals"],
                                          input="\n".join(cases)+"\n", text=True)
            for (goal, expected), line in zip(cases.items(), raw.splitlines(), strict=True):
                plan = json.loads(line)
                assert plan == dict(computer=True, index=expected, end=False), (goal, plan)
                query = page_media.RESULTS.replace("INDEX", str(plan["index"]))
                _, result = await page_media.evaluate(page, query, page.check, target, youtube=True)
                assert result == f"sampleid{expected:03}", (goal, result)
            assert await js("hits") == [f"Video {i}" for i in cases.values()]
            print("2048 Android selection routes and corresponding Chromium clicks passed")
    finally:
        web.close()
        await page.close()
        host.close()
        await tab.cleanup


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(run(Path(folder)))
