"""Map the virtual stream to the compositor's touchscreen region."""
import asyncio
import ctypes as c
import os

TOUCH = 8
DISCONNECT, SEAT_ADDED, SEAT_REMOVED, ADDED, REMOVED, PAUSED, RESUMED = range(2, 9)
UNAVAILABLE = "Cannot isolate phone touch. Check the virtual display and reconnect."


def bindings():
    try:
        lib = c.CDLL("libei.so.1")
        ptr, uint, real = c.c_void_p, c.c_uint32, c.c_double

        def bind(name, result, *args):
            func = getattr(lib, "ei_" + name)
            func.restype = result
            func.argtypes = (ptr, *args)

        for name in ("new_sender", "get_event", "event_get_device", "event_get_seat",
                     "device_ref", "device_touch_new", "unref", "event_unref",
                     "device_unref", "touch_unref"):
            bind(name, ptr)
        for name in ("dispatch", "seat_bind_capabilities", "touch_up",
                     "device_stop_emulating"):
            bind(name, None)
        for name in ("region_get_x", "region_get_y", "region_get_width", "region_get_height"):
            bind(name, uint)
        bind("region_get_mapping_id", c.c_char_p)
        bind("device_get_region", ptr, c.c_size_t)
        bind("device_has_capability", c.c_bool, c.c_int)
        bind("event_get_type", c.c_int)
        bind("setup_backend_fd", c.c_int, c.c_int)
        bind("get_fd", c.c_int)
        bind("device_start_emulating", None, uint)
        bind("now", c.c_uint64)
        bind("device_frame", None, c.c_uint64)
        bind("touch_down", None, real, real)
        bind("touch_motion", None, real, real)
        # Older libei only supports lifting the contact.
        lib.native_cancel = hasattr(lib, "ei_touch_cancel")
        if lib.native_cancel:
            bind("touch_cancel", None)
        else:
            lib.ei_touch_cancel = lib.ei_touch_up
        return lib
    except (OSError, AttributeError) as exc:
        raise RuntimeError("Independent touch requires recent libei. Install libei or libei1.") from exc


def target(regions, mapping):
    matches = [bounds for name, bounds in regions if name == mapping]
    if not mapping or len(matches) != 1:
        raise RuntimeError(UNAVAILABLE)
    left, top, width, height = matches[0]
    if not (2 <= width <= 65536 and 2 <= height <= 65536 and max(left, top) < 2**24):
        raise RuntimeError(UNAVAILABLE)
    for name, (x, y, w, h) in regions:
        if name != mapping and x < left + width and left < x + w and y < top + height and top < y + h:
            raise RuntimeError(UNAVAILABLE)
    return matches[0]


def translate(bounds, size, point):
    left, top, width, height = bounds
    x, y = point
    if not (0 <= x < size[0] and 0 <= y < size[1]):
        raise ValueError("Touch outside display")
    return (left + x * (width - 1) / (size[0] - 1),
            top + y * (height - 1) / (size[1] - 1))


class PanelInput:
    def __init__(self, mapping, size):
        self.mapping = mapping.encode()
        self.size = size
        self.api = bindings()
        self.loop = asyncio.get_running_loop()
        self.ready = asyncio.Event()
        self.ctx = self.fd = self.device = self.contact = None
        self.failed = False
        self.reason = "Touch layout changed or missing. Reconnect the second monitor."
        self.sequence = 0

    async def connect(self, fd):
        self.ctx = self.api.ei_new_sender(None)
        if not self.ctx:
            os.close(fd)
            raise RuntimeError(UNAVAILABLE)
        if self.api.ei_setup_backend_fd(self.ctx, fd):
            raise RuntimeError(UNAVAILABLE)
        self.fd = self.api.ei_get_fd(self.ctx)
        self.loop.add_reader(self.fd, self.dispatch)
        try:
            await asyncio.wait_for(self.ready.wait(), 4)
        except TimeoutError as exc:
            raise RuntimeError(UNAVAILABLE) from exc
        self.check()

    def check(self):
        if self.failed or not self.device:
            raise RuntimeError(self.reason)

    def dispatch(self):
        if not self.ctx or self.failed:
            return
        api = self.api
        api.ei_dispatch(self.ctx)
        while event := api.ei_get_event(self.ctx):
            try:
                kind = api.ei_event_get_type(event)
                if kind == SEAT_ADDED:
                    api.ei_seat_bind_capabilities(api.ei_event_get_seat(event), c.c_int(TOUCH), c.c_void_p())
                elif kind in (DISCONNECT, SEAT_REMOVED):
                    raise RuntimeError(UNAVAILABLE)
                elif kind in (REMOVED, PAUSED) and self.device and api.ei_event_get_device(event) == self.device:
                    raise RuntimeError(UNAVAILABLE)
                elif kind == RESUMED:
                    self.resume(api.ei_event_get_device(event))
            except RuntimeError:
                self.failed = True
                self.loop.remove_reader(self.fd)
                self.ready.set()
                return
            finally:
                api.ei_event_unref(event)

    def resume(self, device):
        api = self.api
        if not api.ei_device_has_capability(device, TOUCH):
            return
        regions = []
        while region := api.ei_device_get_region(device, len(regions)):
            bounds = (api.ei_region_get_x(region), api.ei_region_get_y(region),
                      api.ei_region_get_width(region), api.ei_region_get_height(region))
            regions.append((api.ei_region_get_mapping_id(region), bounds))
        if not any(name == self.mapping for name, _ in regions):
            return
        if self.device:
            raise RuntimeError(UNAVAILABLE)
        # 1.2.1 checks every region instead of accepting a match in any region.
        if len(regions) > 1 and not api.native_cancel:
            self.reason = "Update libei for multiple outputs or disable Independent touch."
            raise RuntimeError(self.reason)
        self.bounds = target(regions, self.mapping)
        self.device = api.ei_device_ref(device)
        self.ready.set()

    async def send(self, op, point):
        # Take pending removal events before using cached region geometry.
        self.dispatch()
        self.check()
        api = self.api
        if op not in ("press", "move", "release") or bool(self.contact) != (op != "press"):
            raise ValueError("Invalid touch lifecycle")
        if op == "release":
            api.ei_touch_up(self.contact)
            api.ei_touch_unref(self.contact)
            self.contact = None
        else:
            x, y = translate(self.bounds, self.size, point)
            if op == "press":
                self.sequence += 1
                api.ei_device_start_emulating(self.device, self.sequence)
                self.contact = api.ei_device_touch_new(self.device)
                if not self.contact:
                    raise RuntimeError(UNAVAILABLE)
                api.ei_touch_down(self.contact, x, y)
            else:
                api.ei_touch_motion(self.contact, x, y)
        api.ei_device_frame(self.device, api.ei_now(self.ctx))
        if op == "release":
            api.ei_device_stop_emulating(self.device)

    def close(self):
        if self.fd is not None:
            self.loop.remove_reader(self.fd)
            self.fd = None
        api = self.api
        if self.contact:
            if not self.failed:
                api.ei_touch_cancel(self.contact)
                api.ei_device_frame(self.device, api.ei_now(self.ctx))
                api.ei_device_stop_emulating(self.device)
            api.ei_touch_unref(self.contact)
            self.contact = None
        if self.device:
            api.ei_device_unref(self.device)
            self.device = None
        if self.ctx:
            api.ei_unref(self.ctx)
            self.ctx = None
