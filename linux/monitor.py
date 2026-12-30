import time
from pathlib import Path

import psutil


class Monitor:
    def __init__(self, supplies=Path("/sys/class/power_supply")):
        self.supplies = supplies
        self.previous = None

    def charging(self):
        # Match the first battery used by psutil on Linux.
        try:
            names = (p.name for p in self.supplies.iterdir()
                     if p.name.startswith("BAT") or "battery" in p.name.lower())
            name = min(names, default=None)
            return bool(name and (self.supplies / name / "status").read_bytes().strip() == b"Charging")
        except OSError:
            return False

    def sample(self):
        stats = {"type": "stats"}
        for key, read in (("ram", psutil.virtual_memory), ("disk", lambda: psutil.disk_usage("/"))):
            try:
                stats[key] = round(read().percent)
            except (OSError, NotImplementedError):
                pass
        try:
            battery = psutil.sensors_battery()
            if battery is not None:
                stats["battery"] = round(battery.percent)
                stats["plugged"] = battery.power_plugged
                stats["charging"] = battery.power_plugged is not False and self.charging()
        except (OSError, NotImplementedError):
            pass
        try:
            cpu = psutil.cpu_times()
            total = sum(cpu) - getattr(cpu, "guest", 0) - getattr(cpu, "guest_nice", 0)
            idle = cpu.idle + getattr(cpu, "iowait", 0)
            net = psutil.net_io_counters()
            now = time.monotonic()
            if self.previous:
                last, old_total, old_idle, old_net = self.previous
                if total > old_total:
                    busy = 1 - (idle - old_idle) / (total - old_total)
                    stats["cpu"] = max(0, min(100, round(100 * busy)))
                if net and old_net and now > last:
                    stats["rx"] = max(0, round((net.bytes_recv - old_net.bytes_recv) / (now - last)))
                    stats["tx"] = max(0, round((net.bytes_sent - old_net.bytes_sent) / (now - last)))
            self.previous = now, total, idle, net
        except (OSError, NotImplementedError):
            pass
        return stats
