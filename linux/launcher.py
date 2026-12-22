import configparser
import locale
import os
import shutil
import subprocess
from pathlib import Path


def application_dirs():
    home = Path.home()
    data = os.environ.get("XDG_DATA_HOME") or home / ".local/share"
    roots = (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
    roots += [home / ".local/share/flatpak/exports/share", "/var/lib/flatpak/exports/share",
              "/var/lib/snapd/desktop"]
    return list(dict.fromkeys(Path(root) / "applications" for root in [data, *roots]
                              if root and Path(root).is_absolute()))


def entry(path, desktops, language):
    parser = configparser.ConfigParser(interpolation=None, strict=False, delimiters=("=",))
    parser.optionxform = str
    parser.read(path, encoding="utf-8")
    app = parser["Desktop Entry"]
    if app.get("Type") != "Application" or any(app.getboolean(k, False) for k in ("Hidden", "NoDisplay")):
        return None
    if app.get("OnlyShowIn") and not desktops.intersection(app["OnlyShowIn"].split(";")):
        return None
    if desktops.intersection(app.get("NotShowIn", "").split(";")):
        return None
    if not app.get("Exec") and not app.getboolean("DBusActivatable", False):
        return None
    if app.get("TryExec") and not shutil.which(app["TryExec"]):
        return None
    names = [f"Name[{language}]", f"Name[{language.split('_')[0]}]", "Name"]
    return next((app[k].strip() for k in names if app.get(k, "").strip()), None)


def installed():
    language = locale.getlocale()[0] or "C"
    desktops = set(os.getenv("XDG_CURRENT_DESKTOP", "").split(":")) - {""}
    seen, apps = set(), []
    for folder in application_dirs():
        for path in sorted(folder.rglob("*.desktop")):
            desktop_id = "-".join(path.relative_to(folder).parts)
            if desktop_id in seen:
                continue
            seen.add(desktop_id)
            try:
                if not path.is_file():
                    continue
                name = entry(path, desktops, language)
                if name:
                    apps.append((name, desktop_id[:-8], path))
            except (KeyError, ValueError, OSError, configparser.Error):
                continue
    return sorted(apps, key=lambda row: row[0].casefold())


def launch(path):
    if not path.is_file():
        raise OSError("App removed")
    subprocess.run(["gio", "launch", str(path)], check=True, timeout=6,
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
