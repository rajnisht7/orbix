import asyncio
import hashlib
import os
import secrets
import tempfile
from pathlib import Path

from PIL import Image
from server import Host
from clipboard_sync import Preview


async def test(folder):
    host = Host(folder, None, None)
    token = secrets.token_urlsafe(32)
    key = hashlib.sha256(token.encode()).hexdigest()
    host.save({key: "Clipboard test"})
    host.set_sharing(key, True)
    await host.clipboard.put("text", "Laptop 📱".encode())
    host.previews[key] = Preview()
    picture = folder / "image.png"
    Image.frombytes("RGB", (1024, 768), os.urandom(1024 * 768 * 3)).save(picture)
    server = await asyncio.start_server(host.handle, "127.0.0.1", 0, ssl=host.context, limit=1024)
    async with server:
        port = server.sockets[0].getsockname()[1]
        address = f"deskpilot1|127.0.0.1|{port}|{host.pin}|{token}"
        client = await asyncio.create_subprocess_exec(
            "java", "-cp", os.environ["PROBE_CP"], "dev.deskpilot.remote.ClipProbe",
            str(picture), host.previews[key].ticket, stdin=asyncio.subprocess.PIPE)
        await client.communicate((address + "\n").encode())
        assert client.returncode == 0
        previews = host.previews[key].items
        assert len(previews) == 2
        assert previews[0][1] == "Phone → लैपटॉप\n".encode()
        assert previews[1][1] == picture.read_bytes()
        assert (await host.clipboard.get())[1] == "Phone → लैपटॉप\n".encode()
        print(picture.stat().st_size, "bytes, image matched, UTF-8 text matched")
        host.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(test(Path(tmp)))
