"""Media actions inside an approved, managed Chromium page."""
import asyncio
import re
from urllib.parse import parse_qs, urlsplit

from workflow import SITES

# Only fixed expressions run in the isolated world. No page text leaves the browser.
RESULTS = """
(() => {
  const seen = new Set();
  const links = [];
  const root = document.querySelector('ytd-search #primary, ytm-search') || document;
  const cards = root.querySelectorAll('ytd-video-renderer, ytm-video-with-context-renderer, ytd-rich-item-renderer, yt-lockup-view-model');
  for (const card of cards) {
    if (!card.getClientRects().length || card.closest('[hidden], [aria-hidden="true"], ytd-ad-slot-renderer, ytd-promoted-video-renderer, ytd-reel-shelf-renderer, ytd-playlist-renderer, ytd-secondary-search-container-renderer')) continue;
    const link = card.querySelector('a[href^="/watch?"], a[href^="https://www.youtube.com/watch?"]');
    if (!link || link.target && link.target !== '_self') continue;
    const url = new URL(link.href);
    const id = url.searchParams.get('v');
    if (url.origin !== location.origin || url.pathname !== '/watch' || !id || seen.has(id)) continue;
    seen.add(id);
    links.push(link);
  }
  const link = links[INDEX - 1];
  if (!link) return links.length ? 'missing' : 'empty';
  const id = new URL(link.href).searchParams.get('v');
  if (!/^[a-zA-Z0-9_-]{11}$/.test(id)) return 'missing';
  link.click();
  return id;
})()
"""

PLAYING = """
(() => {
  const v = document.querySelector('#movie_player video, video.html5-main-video');
  if (!v || v.closest('.ad-showing') || v.ended || v.paused || v.readyState < 2) return -1;
  return v.currentTime;
})()
"""

WATCH = """
(() => {
  const active = [...document.querySelectorAll('video')].filter(v => {
    const r = v.getBoundingClientRect();
    return !v.paused && !v.ended && v.readyState >= 2 && !v.closest('.ad-showing')
      && r.width && r.height && r.bottom > 0 && r.top < innerHeight && r.left < innerWidth && r.right > 0;
  });
  if (active.length !== 1) return false;
  const v = active[0];
  globalThis.orbixVideo = {v, src: v.currentSrc, url: location.href, time: v.currentTime};
  return true;
})()
"""

STATE = """
(() => {
  const state = globalThis.orbixVideo;
  if (!state) return 'changed';
  const v = state.v;
  if (!v.isConnected || v.currentSrc !== state.src || location.href !== state.url || v.closest('.ad-showing')
      || document.querySelector('input:focus, textarea:focus, [contenteditable=true]:focus')) return 'changed';
  if (v.ended) return 'ended';
  if (v.loop && !v.seeking && state.time >= v.duration - 0.35 && state.time > v.duration / 2
      && v.currentTime < Math.min(0.35, v.duration / 2)) return 'ended';
  if (!v.seeking) state.time = v.currentTime;
  return 'waiting';
})()
"""


def youtube_page(url):
    return url.scheme == "https" and url.hostname in ("www.youtube.com", "m.youtube.com", "youtube.com")


async def evaluate(page, expression, check, target=None, *, youtube=False):
    async with page.tab.lock:
        check()
        frame = (await page.send("Page.getFrameTree"))["frameTree"]["frame"]
        if target and (page.target, frame["loaderId"], frame.get("url")) != target:
            raise RuntimeError("Private page changed. No input sent.")
        url = urlsplit(frame["url"])
        if youtube and not youtube_page(url):
            return url, None
        world = await page.send("Page.createIsolatedWorld", frameId=frame["id"], worldName="orbix-media")
        check()
        response = await page.send("Runtime.evaluate", expression=expression,
                                   contextId=world["executionContextId"], returnByValue=True)
        if "exceptionDetails" in response:
            raise RuntimeError("Unable to read media in this page.")
        return url, response["result"].get("value")


SHORTS = SITES["shorts"]
NAVIGATION = ("open_shorts", "next_short", "previous_short", "key_down", "key_up", "scroll_down", "scroll_up")
PAGE = """
(() => {
  const e = document.activeElement;
  if (e && (e.isContentEditable || e.matches('input,textarea,select,iframe,[role=textbox]'))) return null;
  return [innerWidth, innerHeight];
})()
"""
SHORT_TIME = """
(() => {
  const v = [...document.querySelectorAll('video')].find(v => {
    const r = v.getBoundingClientRect();
    return r.width && r.height && r.top < innerHeight / 2 && r.bottom > innerHeight / 2
      && r.left < innerWidth && r.right > 0 && !v.closest('.ad-showing');
  });
  return v && !v.paused && !v.ended && v.readyState >= 2 ? v.currentTime : null;
})()
"""


def short_id(url):
    match = re.fullmatch(r"/shorts/([A-Za-z0-9_-]{11})/?", url.path)
    return match[1] if match and youtube_page(url) else None


async def navigate(page, target, op, check, tick):
    opening = op == "open_shorts"
    prior = None
    if opening:
        async with page.tab.lock:
            if await page.identity() != target:
                raise RuntimeError("Private page changed. No navigation sent.")
            check()
            reply = await page.send("Page.navigate", url=SHORTS)
            if reply.get("errorText"):
                return "Could not open YouTube Shorts."
    else:
        url, viewport = await evaluate(page, PAGE, check, target)
        prior = short_id(url)
        if op.endswith("_short") and not prior:
            return "Open a YouTube Short in this tab first. No key sent."
        if not viewport or min(viewport) <= 0:
            return "Check page focus. No input sent."
        down = op in ("next_short", "key_down", "scroll_down")
        check()
        if op.startswith("scroll_"):
            direction = "down" if down else "up"
            await page.apply(target, direction, [v // 2 for v in viewport], None)
            sent = f"Sent one scroll {direction}."
        else:
            key = "DOWN" if down else "UP"
            await page.apply(target, "key", None, key)
            sent = f"Sent {key} once."
        if not prior:
            return sent

    deadline = asyncio.get_running_loop().time() + (10 if opening else 4)
    selected = previous = None
    while asyncio.get_running_loop().time() < deadline:
        await tick(.2)
        try:
            url, position = await evaluate(page, SHORT_TIME, check, youtube=True)
        except ValueError:
            # Navigation can replace the execution context between reads.
            continue
        current = short_id(url)
        if current is None or current == prior:
            continue
        if selected and current != selected:
            return "Short changed again. Playback unconfirmed."
        selected = current
        if position is not None and previous is not None and position > previous:
            return "Verified Shorts playback." if opening else "Verified a different Short is playing."
        previous = position
    if selected:
        return "Short opened. Playback unconfirmed."
    return "Could not verify Shorts playback." if opening else sent + " Short change unconfirmed."


async def run(page, target, msg, check, pulse, budget):
    loop = asyncio.get_running_loop()
    next_pulse = loop.time() + 3

    async def tick(interval):
        nonlocal next_pulse
        await asyncio.sleep(interval)
        check()
        if loop.time() >= next_pulse:
            await pulse()
            next_pulse = loop.time() + 3

    if msg["op"] in NAVIGATION:
        return await navigate(page, target, msg["op"], check, tick)

    if msg["op"] == "play_result":
        index = msg.get("index")
        if type(index) is not int or not 1 <= index <= 99:
            raise RuntimeError("Invalid result number")
        query = RESULTS.replace("INDEX", str(index))
        deadline = loop.time() + 3
        while True:
            url, result = await evaluate(page, query, check, target, youtube=True)
            if result is None:
                return None
            if result not in ("empty", "missing"):
                break
            if loop.time() >= deadline:
                if result == "empty":
                    return None
                return "That video number is not loaded. No link opened."
            await tick(.25)
        if not isinstance(result, str) or not re.fullmatch("[A-Za-z0-9_-]{11}", result):
            return "Could not confirm the selected video."
        deadline = loop.time() + 12
        previous = None
        while loop.time() < deadline:
            await tick(.3)
            current, position = await evaluate(page, PLAYING, check, youtube=True)
            if current.path == "/watch" and parse_qs(current.query).get("v") == [result] and position is not None and position >= 0:
                if previous is not None and position > previous:
                    return f"Verified playback of video {index}."
                previous = position
        return f"Selected video {index}. Playback could not be verified."

    _, active = await evaluate(page, WATCH, check, target)
    if active is not True:
        return "Need one visible playing video. No key sent."
    deadline = loop.time() + budget
    while loop.time() < deadline:
        await tick(.15)
        _, state = await evaluate(page, STATE, check, target)
        if state == "ended":
            check()
            await page.apply(target, "key", None, "DOWN")
            return "Video ended. Sent Down once."
        if state != "waiting":
            return "Video or focus changed. No key sent."
    return "Playback wait expired. No key sent."
