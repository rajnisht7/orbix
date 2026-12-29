"""Exercise native cancellation and the old single-region fallback."""
import unittest
from unittest.mock import Mock, patch

from panel_input import PanelInput, bindings


class LibraryCompatibility(unittest.TestCase):
    def test_contact_cleanup(self):
        for native in (False, True):
            lib = Mock()
            if not native:
                del lib.ei_touch_cancel
            with patch("panel_input.c.CDLL", return_value=lib):
                api = bindings()
            for i in range(2052):
                panel = object.__new__(PanelInput)
                panel.api = api
                panel.device, panel.contact = 22, i + 1
                panel.failed = False
                panel.ctx = panel.fd = None
                lib.reset_mock()
                panel.close()
                panel.close()
                if native:
                    lib.ei_touch_cancel.assert_called_once_with(i + 1)
                    lib.ei_touch_up.assert_not_called()
                else:
                    lib.ei_touch_up.assert_called_once_with(i + 1)
                lib.ei_touch_unref.assert_called_once_with(i + 1)
                lib.ei_device_stop_emulating.assert_called_once_with(22)

    def test_required_symbol_still_checked(self):
        lib = Mock()
        del lib.ei_touch_motion
        with patch("panel_input.c.CDLL", return_value=lib), self.assertRaises(RuntimeError):
            bindings()

    def test_legacy_multi_output_guard(self):
        lib = Mock(native_cancel=False)
        lib.ei_device_get_region.side_effect = [1, 2, None]
        lib.ei_region_get_mapping_id.side_effect = [b"desktop", b"phone"]
        panel = object.__new__(PanelInput)
        panel.api, panel.mapping, panel.device = lib, b"phone", None
        with self.assertRaisesRegex(RuntimeError, "Update libei"):
            panel.resume(1)
        lib.ei_device_ref.assert_not_called()
