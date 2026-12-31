"""Use two real X11 windows in Xvfb as a stand-in for the portal's selected node."""
import asyncio
import io
import tkinter as tk
from dbus_next import Variant
from PIL import Image

from portal import window_stream


async def main():
    selected = tk.Tk()
    other = tk.Toplevel(selected)
    selected.geometry("320x180+0+0")
    other.geometry("320x180+350+0")
    selected.configure(bg="red")
    other.configure(bg="blue")
    selected.update()
    xid = selected.winfo_id()
    _, filters = window_stream([(xid, {"source_type": Variant("u", 2)})], "smooth")
    process = await asyncio.create_subprocess_exec(
        "gst-launch-1.0", "-q", "ximagesrc", f"xid={xid}", "remote=true", "use-damage=false", "show-pointer=false",
        "!", "video/x-raw,framerate=60/1", "!", "identity", *filters,
        stdout=asyncio.subprocess.PIPE, limit=2**21)
    try:
        shades = set()
        for n in range(2052):
            front = other if n % 2 else selected
            front.focus_force()
            selected.configure(bg="#ff3000" if n % 3 else "red")
            other.configure(bg="blue" if n % 5 else "green")
            selected.update()
            assert selected.focus_get() == front
            data = await asyncio.wait_for(process.stdout.readuntil(b"\xff\xd9"), 3)
            with Image.open(io.BytesIO(data)) as image:
                assert image.size == (320, 180)
                r, g, b = image.getpixel((160, 90))
                assert r > 200 and g < 80 and b < 30, (n, r, g, b)
                shades.add(g > 20)
        assert len(shades) == 2
        print("2052 X11 focus switches and selected-window frame checks passed")
    finally:
        if process.returncode is None:
            process.kill()
        await process.communicate()
        selected.destroy()


if __name__ == "__main__":
    asyncio.run(main())
