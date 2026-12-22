import unittest
from unittest.mock import patch
import browse


class BrowserTests(unittest.TestCase):
    def test_browser_flags_and_query_encoding(self):
        flags = {"brave": "--incognito", "chrome": "--incognito", "edge": "--inprivate",
                 "firefox": "--private-window", "chromium": "--incognito"}
        with patch("browse.shutil.which", side_effect=lambda name: "/bin/" + name):
            for browser, flag in flags.items():
                args = browse.command(browser + "|private|web|funny episode & हिंदी")
                self.assertEqual(args[1], flag)
                self.assertEqual(len(args), 3)
                self.assertTrue(args[-1].startswith("https://www.google.com/search?q=funny+episode+%26+%"))
                self.assertEqual(browse.command(browser + "|private|home|-")[-1], "about:blank")
                self.assertEqual(len(browse.command(browser + "|normal|site|gmail")), 2)

    @patch("browse.shutil.which", return_value=None)
    def test_no_default_browser_fallback(self, which):
        with self.assertRaisesRegex(ValueError, "Could not find Brave"):
            browse.command("brave|private|web|something")

    def test_flatpak(self):
        with patch("browse.shutil.which", side_effect=lambda name: name if name == "flatpak" else None), \
                patch("browse.subprocess.run") as info:
            info.return_value.returncode = 0
            self.assertEqual(browse.command("brave|private|youtube|funny episode"),
                             ["flatpak", "run", "com.brave.Browser", "--incognito",
                              "https://www.youtube.com/results?search_query=funny+episode"])

    def test_unknown_targets(self):
        for value in ("sh|private|home|-", "brave|normal|file|test", "firefox|private|site|bad",
                      "brave|normal|web|", "chrome|unknown|web|test", "hello"):
            with self.assertRaises(ValueError):
                browse.parse(value)

    def test_failure_and_revocation(self):
        with patch("browse.shutil.which", return_value="/bin/brave"), patch("browse.subprocess.Popen") as launch:
            with self.assertRaises(ValueError):
                browse.launch("brave|private|web|test", lambda: False)
            launch.assert_not_called()
            launch.return_value.wait.return_value = 1
            with self.assertRaisesRegex(ValueError, "rejected"):
                browse.launch("brave|private|web|test", lambda: True)
