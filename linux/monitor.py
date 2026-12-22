import time

import psutil


class Monitor:
    def __init__(self):
        self.previous = None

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
