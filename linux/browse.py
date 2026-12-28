"""Open links in the chosen browser."""
import shutil
import subprocess
import threading
from urllib.parse import quote_plus

from workflow import SITES

BROWSERS = {
    "brave": (("brave", "brave-browser", "brave-browser-stable", "brave-bin"), "com.brave.Browser", "--incognito"),
    "firefox": (("firefox", "firefox-esr"), "org.mozilla.firefox", "--private-window"),
    "chrome": (("google-chrome-stable", "google-chrome"), "com.google.Chrome", "--incognito"),
    "chromium": (("chromium", "chromium-browser"), "org.chromium.Chromium", "--incognito"),
    "edge": (("microsoft-edge-stable", "microsoft-edge"), "com.microsoft.Edge", "--inprivate"),
}


def parse(value):
    fields = value.split("|", 3)
    if len(fields) != 4:
        raise ValueError("Incomplete browser request")
    browser, mode, kind, target = fields
    if browser not in BROWSERS or mode not in ("private", "normal") or not target.strip():
        raise ValueError("Invalid browser, mode or target")
    if kind in ("web", "youtube") and target.strip() == "-":
        raise ValueError("Missing search query")
    if kind == "site" and target in SITES:
        url = SITES[target]
    elif kind == "home" and target == "-":
        url = "about:blank"
    elif kind == "web":
        url = "https://www.google.com/search?q=" + quote_plus(target)
    elif kind == "youtube":
        url = "https://www.youtube.com/results?search_query=" + quote_plus(target)
    else:
        raise ValueError("Unknown browser destination")
    return browser, mode, url


def command(value):
    return destination(*parse(value))


def destination(browser, mode, url):
    if browser not in BROWSERS or mode not in ("private", "normal"):
        raise ValueError("Invalid browser selection")
    names, flatpak_id, flag = BROWSERS[browser]
    executable = next((path for name in names if (path := shutil.which(name))), None)
    if executable:
        args = [executable]
    elif shutil.which("flatpak") and subprocess.run(
            ["flatpak", "info", flatpak_id], timeout=5, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL).returncode == 0:
        args = ["flatpak", "run", flatpak_id]
    else:
        raise ValueError(f"Could not find {browser.title()} on Linux. No other browser was used.")
    if mode == "private":
        args.append(flag)
    return [*args, url]


def launch(value, allowed):
    return start(command(value), allowed)


def start(args, allowed):
    if not allowed():
        raise ValueError("Apps access disabled")
    process = subprocess.Popen(args, start_new_session=True, stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        if process.wait(timeout=.6):
            raise ValueError("Browser rejected the request. Check your Linux desktop session.")
    except subprocess.TimeoutExpired:
        threading.Thread(target=process.wait, daemon=True).start()
    return "Browser launch requested"
