"""Answer discovery requests from paired phones."""
import asyncio
import hmac
import ipaddress
import socket
import struct
import time

PORT = 47833
MAGIC = b"ORBX1"
HEADER = len(MAGIC) + 16


def reply(data, devices, ip, port):
    if len(data) != HEADER + 32 or not data.startswith(MAGIC):
        return None
    prefix = data[:HEADER]
    for digest in devices:
        if len(digest) != 64:
            continue
        try:
            key = bytes.fromhex(digest)
        except ValueError:
            continue
        if hmac.compare_digest(data[HEADER:], hmac.digest(key, prefix, "sha256")):
            endpoint = socket.inet_aton(ip) + struct.pack("!H", port)
            body = prefix + endpoint
            return body + hmac.digest(key, body, "sha256")
    return None


class Discovery(asyncio.DatagramProtocol):
    def __init__(self, devices):
        self.devices = devices
        self.transport = None
        self.endpoint = None
        self.start = self.count = 0

    async def start_server(self, port=PORT):
        await asyncio.get_running_loop().create_datagram_endpoint(
            lambda: self, local_addr=("0.0.0.0", port), family=socket.AF_INET)

    def connection_made(self, transport):
        self.transport = transport

    def datagram_received(self, data, addr):
        if not self.endpoint or not data.startswith(MAGIC):
            return
        ip, port = self.endpoint
        if ipaddress.ip_address(ip).is_loopback != ipaddress.ip_address(addr[0]).is_loopback:
            return
        now = time.monotonic()
        if now - self.start >= 1:
            self.start, self.count = now, 0
        if self.count >= 40:
            return
        self.count += 1
        packet = reply(data, self.devices(), ip, port)
        if packet:
            self.transport.sendto(packet, addr)

    def close(self):
        if self.transport:
            self.transport.close()
