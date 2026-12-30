import tempfile
import unittest
from collections import namedtuple
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

from backlight import Backlight
from controls import Controls
from monitor import Monitor


class Brightness(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.run = Mock(side_effect=FileNotFoundError())
        self.light = Backlight(self.run, self.root)
        self.light.override = None
        self.light.plasma = False

    def panel(self, name="intel_backlight", maximum=200, value=80):
        folder = self.root / name
        folder.mkdir()
        (folder / "max_brightness").write_text(str(maximum))
        (folder / "brightness").write_text(str(value))
        return folder / "brightness"

    def test_no_brightnessctl_logind(self):
        path = self.panel()

        def run(*args):
            if args[0] == "brightnessctl":
                raise FileNotFoundError()
            self.assertEqual(args[-5:], ("SetBrightness", "ssu", "backlight", "intel_backlight", "150"))
            path.write_text(args[-1])

        self.run.side_effect = run
        self.assertEqual(self.light.read(), 40)
        self.light.set(75)
        self.assertEqual(self.light.read(), 75)
        self.assertEqual(self.run.call_count, 2)

    def test_direct_write_and_floor(self):
        path = self.panel()
        self.light.set(0)
        self.assertEqual(path.read_text(), "2")
        self.light.set(100)
        self.assertEqual(self.light.read(), 100)

    def test_device_selection(self):
        other = self.panel("acpi_video0", 10, 1)
        native = self.panel()
        self.light.set(70)
        self.assertEqual(native.read_text(), "140")
        self.assertEqual(other.read_text(), "1")
        self.light.override = "acpi_video0"
        self.light.set(60)
        self.assertEqual(other.read_text(), "6")
        self.light.override = "missing"
        with self.assertRaises(OSError):
            self.light.set(50)

    def test_brightnessctl_exact_device(self):
        path = self.panel()
        self.run.side_effect = lambda *args: path.write_text(args[-1])
        self.light.set(65)
        self.run.assert_called_once_with("brightnessctl", "-c", "backlight", "-d",
                                         "intel_backlight", "set", "130")

    def test_zero_max_and_kde(self):
        self.panel(maximum=0)
        self.run.side_effect = ["i 1000", "i 500", "i 1000", "", "i 1000", "i 750"]
        self.assertEqual(self.light.read(), 50)
        self.light.set(75)
        self.assertEqual(self.run.call_args_list[3].args[-3:], ("setBrightness", "i", "750"))

    def test_no_change_is_an_error(self):
        self.panel()
        self.run.side_effect = None
        self.run.return_value = ""
        with patch.object(Path, "write_text", side_effect=PermissionError()), self.assertRaises(OSError):
            self.light.set(77)

    def test_no_hardware(self):
        with self.assertRaises(OSError):
            self.light.read()
        with self.assertRaises(OSError):
            self.light.set(35)


class Power(unittest.TestCase):
    @patch("controls.run")
    def test_actions(self, run):
        controls = Controls()
        for name in ("lock", "suspend", "restart", "shutdown"):
            result = controls.apply({"type": name, "confirmed": True})
            self.assertEqual(result, {"type": "accepted", "action": name})
        self.assertEqual(run.call_args_list, [
            call("loginctl", "lock-session", "auto"),
            call("systemctl", "--no-ask-password", "suspend"),
            call("systemctl", "--no-ask-password", "reboot"),
            call("systemctl", "--no-ask-password", "poweroff")])

    @patch("controls.run")
    def test_confirmation_required(self, run):
        for action in ("lock", "suspend", "restart", "shutdown"):
            for confirmed in (1, "yes", False, None):
                with self.assertRaises(ValueError):
                    Controls().apply({"type": action, "confirmed": confirmed})
        run.assert_not_called()

    @patch("controls.run", side_effect=[PermissionError(), "", PermissionError()])
    def test_lock_fallback_and_denied_shutdown(self, run):
        controls = Controls()
        controls.apply({"type": "lock", "confirmed": True})
        self.assertEqual(run.call_args.args[-1], "Lock")
        with self.assertRaises(PermissionError):
            controls.apply({"type": "shutdown", "confirmed": True})


class Monitoring(unittest.TestCase):
    @patch("monitor.time.monotonic", side_effect=[10, 12])
    @patch("monitor.psutil")
    def test_samples(self, system, clock):
        cpu = namedtuple("Cpu", "user idle")
        system.cpu_times.side_effect = [cpu(10, 10), cpu(15, 25)]
        system.virtual_memory.return_value.percent = 63
        system.disk_usage.return_value.percent = 39
        system.sensors_battery.side_effect = [None, SimpleNamespace(percent=78, power_plugged=True)]
        system.net_io_counters.side_effect = [SimpleNamespace(bytes_recv=100, bytes_sent=300),
                                             SimpleNamespace(bytes_recv=900, bytes_sent=200)]
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        monitor = Monitor(Path(temp.name))
        self.assertEqual(monitor.sample(), {"type": "stats", "ram": 63, "disk": 39})
        self.assertEqual(monitor.sample(), {"type": "stats", "ram": 63, "disk": 39,
                                          "battery": 78, "plugged": True, "charging": False, "cpu": 25,
                                          "rx": 400, "tx": 0})

    @patch("monitor.psutil.sensors_battery")
    def test_charge_changes(self, read):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            monitor = Monitor(root)
            for name in ("BAT1", "BAT0"):
                (root / name).mkdir()
                (root / name / "status").write_text("Charging")
            read.return_value = SimpleNamespace(percent=71, power_plugged=True)
            status = root / "BAT0" / "status"
            for state in ("Charging", "Full", "Not charging", "Discharging", "Unknown", "Charging"):
                status.write_text(state + "\n")
                self.assertEqual(monitor.sample()["charging"], state == "Charging")
            read.return_value.power_plugged = False
            self.assertFalse(monitor.sample()["charging"])
            status.unlink()
            read.return_value.power_plugged = True
            self.assertFalse(monitor.sample()["charging"])
            read.return_value = None
            self.assertNotIn("charging", monitor.sample())

    def test_live(self):
        monitor = Monitor()
        for sample in (monitor.sample(), monitor.sample()):
            self.assertIn("ram", sample)
            self.assertIn("disk", sample)
            for key in {"ram", "cpu", "disk", "battery"}.intersection(sample):
                self.assertTrue(0 <= sample[key] <= 100)
