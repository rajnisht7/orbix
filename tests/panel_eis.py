"""Simulate a two-output compositor using the real libeis wire protocol."""
import asyncio
import ctypes as c
import statistics
import time
import sys
from types import SimpleNamespace

from portal import Portal, REMOTE


class Desktop:
    def __init__(self, regions):
        self.regions = regions
        self.received = asyncio.Queue()
        self.lib = lib = c.CDLL("libeis.so.1")
        ptr, num, string = c.c_void_p, c.c_uint32, c.c_char_p

        def bind(name, result=None, *args):
            fn = getattr(lib, "eis_" + name)
            fn.argtypes = (ptr, *args)
            fn.restype = result

        for name in ("new", "get_event", "event_get_client", "event_get_seat",
                     "seat_new_device", "device_new_region", "event_unref",
                     "region_unref", "unref", "seat_unref", "device_unref"):
            bind(name, ptr)
        for name in ("setup_backend_fd", "backend_fd_add_client", "get_fd", "event_get_type"):
            bind(name, c.c_int)
        for name in ("client_connect", "dispatch", "seat_add", "device_add",
                     "device_resume", "device_remove", "region_add"):
            bind(name)
        bind("device_pause")
        bind("client_new_seat", ptr, string)
        for name in ("seat_configure_capability", "device_configure_type", "device_configure_capability"):
            bind(name, None, num)
        bind("device_configure_name", None, string)
        bind("region_set_mapping_id", None, string)
        bind("region_set_offset", None, num, num)
        bind("region_set_size", None, num, num)
        bind("region_set_physical_scale", None, c.c_double)
        bind("event_touch_get_x", c.c_double)
        bind("event_touch_get_y", c.c_double)
        self.ctx = lib.eis_new(None)
        self.device = self.seat = None
        self.removed = False
        assert lib.eis_setup_backend_fd(self.ctx) == 0
        self.fd = lib.eis_get_fd(self.ctx)
        asyncio.get_running_loop().add_reader(self.fd, self.dispatch)

    async def connect(self, interface, method, signature, body):
        assert (interface, method, signature, body) == (REMOTE, "ConnectToEIS", "oa{sv}", ["/session", {}])
        return SimpleNamespace(body=[0], unix_fds=[self.lib.eis_backend_fd_add_client(self.ctx)])

    def dispatch(self):
        lib = self.lib
        lib.eis_dispatch(self.ctx)
        while event := lib.eis_get_event(self.ctx):
            kind = lib.eis_event_get_type(event)
            if kind == 1:
                client = lib.eis_event_get_client(event)
                lib.eis_client_connect(client)
                self.seat = lib.eis_client_new_seat(client, b"test")
                lib.eis_seat_configure_capability(self.seat, 8)
                lib.eis_seat_add(self.seat)
            elif kind == 3 and not self.device:
                self.device = d = lib.eis_seat_new_device(self.seat)
                lib.eis_device_configure_type(d, 1)
                lib.eis_device_configure_name(d, b"touch")
                lib.eis_device_configure_capability(d, 8)
                for name, (x, y, width, height) in self.regions:
                    region = lib.eis_device_new_region(d)
                    lib.eis_region_set_mapping_id(region, name)
                    lib.eis_region_set_offset(region, x, y)
                    lib.eis_region_set_size(region, width, height)
                    lib.eis_region_set_physical_scale(region, 1.5)
                    lib.eis_region_add(region)
                    lib.eis_region_unref(region)
                lib.eis_device_add(d)
                lib.eis_device_resume(d)
            elif kind in (800, 802):
                px = lib.eis_event_touch_get_x(event)
                py = lib.eis_event_touch_get_y(event)
                hits = [name for name, (x, y, w, h) in self.regions if x <= px < x+w and y <= py < y+h]
                self.received.put_nowait((kind, hits, px, py))
            elif kind == 801:
                self.received.put_nowait((kind,))
            lib.eis_event_unref(event)

    def close(self):
        asyncio.get_running_loop().remove_reader(self.fd)
        if self.device:
            if not self.removed:
                self.lib.eis_device_remove(self.device)
            self.lib.eis_device_unref(self.device)
        if self.seat:
            self.lib.eis_seat_unref(self.seat)
        self.lib.eis_unref(self.ctx)


async def exercise(pc, phone):
    server = Desktop(([(b"eDP-1", pc)] if pc else []) + [(b"Virtual-1", phone)])
    panel = Portal(True, "light")
    panel.independent = True
    panel.bus = SimpleNamespace(connected=True, disconnect=lambda: None)
    panel.session = "/session"
    panel.call = server.connect
    panel.mapping = "Virtual-1"
    panel.size = 960, 540
    timings = []
    try:
        await panel.connect_panel("Virtual-1")
        for i in range(2052):
            x, y = i * 127 % 960, i * 23 % 540
            start = time.perf_counter_ns()
            await panel.input("press", (x, y))
            await panel.input("move", (959-x, 539-y))
            await panel.input("release", None)
            for code, u, v in ((800, x, y), (802, 959-x, 539-y)):
                kind, hits, px, py = await server.received.get()
                assert kind == code and hits == [b"Virtual-1"], (kind, hits, px, py)
                assert abs(px - (phone[0]+u*(phone[2]-1)/959)) < .02
                assert abs(py - (phone[1]+v*(phone[3]-1)/539)) < .02
            assert await server.received.get() == (801,)
            timings.append((time.perf_counter_ns()-start)/1e6)
        server.dispatch()
        if phone[1]:
            server.lib.eis_device_pause(server.device)
        else:
            server.lib.eis_device_remove(server.device)
            server.removed = True
        server.dispatch()
        while not panel.panel.failed:
            await asyncio.sleep(.001)
        try:
            await panel.input("press", (10, 10))
        except RuntimeError:
            pass
        else:
            raise AssertionError("Inactive device accepted input")
        assert server.received.empty()
        print(phone, len(timings), "contacts, p95 ms", round(statistics.quantiles(timings, n=100)[94], 3))
    finally:
        panel.session = None
        await panel.close()
        server.close()


async def run():
    async with asyncio.timeout(60):
        if sys.argv[1:] == ["--single"]:
            await exercise(None, (0, 0, 1280, 720))
            return
        for pc, phone in [
            ((0, 0, 1920, 1080), (1920, 125, 1280, 720)),
            ((800, 0, 1920, 1080), (0, 0, 800, 1280)),
            ((0, 0, 1920, 1080), (100, 1080, 1024, 576)),
            ((0, 720, 1920, 1080), (40, 0, 1280, 720)),
        ]:
            await exercise(pc, phone)


if __name__ == "__main__":
    asyncio.run(run())
