"""Run with Playwright Chromium. Simulate only the browser's source chooser."""
import asyncio
import io
import os
from unittest.mock import patch

from PIL import Image
from playwright.async_api import async_playwright

from window_surface import BrowserSurface

CHOOSER = """kind => {
    const selected = document.createElement('canvas');
    selected.width = 96;
    selected.height = 80;
    const ctx = selected.getContext('2d');
    const stream = selected.captureStream(0);
    const track = stream.getVideoTracks()[0];
    let deviceId = "original";
    track.getSettings = () => ({displaySurface:kind, deviceId});
    window.retarget = () => { deviceId = "other"; paint(0); };
    window.paint = i => {
        document.body.style.background = i % 2 ? 'blue' : 'green';
        ctx.fillStyle = 'red';
        ctx.fillRect(0,0,96,80);
        ctx.fillStyle = 'yellow';
        ctx.fillRect(i%96,0,1,16);
        track.requestFrame();
    };
    navigator.mediaDevices.getDisplayMedia = async options => {
        if (options.audio || options.surfaceSwitching !== 'exclude'
            || options.monitorTypeSurfaces !== 'exclude') throw Error('Invalid options');
        paint(0);
        return stream;
    };
}"""


async def exercise(page, kind, result):
    source = BrowserSurface(kind)
    source.want_video = os.getenv("ORBIX_TEST_VP8") == "1"
    use_video = source.want_video
    if use_video:
        import av
        decoder = av.CodecContext.create("vp8", "r")
    urls = asyncio.Queue()
    loop = asyncio.get_running_loop()

    def open_page(url):
        loop.call_soon_threadsafe(urls.put_nowait, url)
        return True

    with patch("webbrowser.open_new_tab", open_page):
        start = asyncio.create_task(source.start())
        try:
            await page.goto(await urls.get())
            await page.evaluate(CHOOSER, result)
            await page.locator("button").click()
            if kind != result:
                try:
                    await asyncio.wait_for(start, 4)
                except RuntimeError:
                    assert source.latest is None
                    return
                raise AssertionError("Wrong source accepted")
            await page.wait_for_function("() => document.querySelector('button').innerText === 'Stop sharing'")
            await page.evaluate("paint(1)")
            await asyncio.wait_for(start, 5)
            if use_video:
                assert source.video
            for i in range(2052):
                data = await asyncio.wait_for(source.next_frame(), 2)
                if use_video:
                    decoded, = decoder.decode(av.Packet(data))
                    frame = decoded.to_image()
                else:
                    frame = Image.open(io.BytesIO(data))
                with frame as image:
                    r, g, b = image.getpixel((45, 50))
                    assert r > 200 and max(g, b) < 40
                if i < 2051:
                    await page.evaluate("i=>paint(i)", i)
            if use_video:
                # Stall the receiver. Only two packets may leave the browser.
                await page.wait_for_function("pending === 0 && encoding === 0")
                await page.evaluate("paint(41)")
                await page.wait_for_function("pending === 1")
                await page.evaluate("paint(42)")
                await page.wait_for_function("pending === 2")
                await page.evaluate("""async () => {
                    for (let n = 0; n < 8; n++) {
                        paint(n);
                        await new Promise(requestAnimationFrame);
                        if (pending !== 2 || encoding !== 0) throw Error("Unbounded capture");
                    }
                }""")
                for _ in range(3):
                    packet = await asyncio.wait_for(source.next_frame(), 2)
                    assert packet and len(decoder.decode(av.Packet(packet))) == 1
                await page.wait_for_function("pending === 0 && encoding === 0")
            if kind == "browser":
                await page.evaluate("retarget()")
            else:
                await page.locator("button").click()
            async with asyncio.timeout(2):
                while not source.closed:
                    await asyncio.sleep(.01)
            if kind == "browser":
                assert await page.locator("h1").inner_text() == "Source changed"
            print(kind, "2052 foreground changes with a fixed synthetic browser track passed", flush=True)
        finally:
            start.cancel()
            await asyncio.gather(start, return_exceptions=True)
            await source.close()


async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
        page = await browser.new_page()
        page.on("pageerror", lambda error: print(error, flush=True))
        for kind in ("browser", "window"):
            for result in ("monitor", "browser", "window"):
                await exercise(page, kind, result)
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
