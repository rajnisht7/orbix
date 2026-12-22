import asyncio
import io
from PIL import Image
from clipboard_sync import Clipboard, fingerprint


async def check():
    clipboard = Clipboard()
    png = io.BytesIO()
    Image.new("RGB", (40, 25), "navy").save(png, "PNG")
    for kind, data in [("text", "कॉप़ी 📱\nLinux\n".encode()), ("image", png.getvalue()),
                       ("text", b"after image")]:
        await clipboard.put(kind, data)
        actual = await clipboard.get()
        assert actual == (kind, data, fingerprint(kind, data)), actual
        print(kind, len(data), "bytes round-tripped")


if __name__ == "__main__":
    asyncio.run(check())
