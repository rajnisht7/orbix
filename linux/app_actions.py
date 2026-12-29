"""Use desktop entry actions through GIO. Never parse command lines."""
import ctypes as c
from functools import lru_cache
from pathlib import Path
import re


@lru_cache(maxsize=1)
def gio():
    lib = c.CDLL("libgio-2.0.so.0")
    ptr, text = c.c_void_p, c.c_char_p
    for name, result, args in (
        ("g_desktop_app_info_new_from_filename", ptr, [text]),
        ("g_desktop_app_info_list_actions", c.POINTER(text), [ptr]),
        ("g_desktop_app_info_launch_action", None, [ptr, text, ptr]),
        ("g_app_info_launch", c.c_int, [ptr, ptr, ptr, ptr]),
        ("g_object_unref", None, [ptr]),
    ):
        func = getattr(lib, name)
        func.restype, func.argtypes = result, args
    return lib


def controls(path, action=None, allowed=None):
    lib = gio()
    info = lib.g_desktop_app_info_new_from_filename(bytes(Path(path).absolute()))
    if not info:
        raise ValueError("Application no longer available")
    try:
        if action == "":
            allowed()
            if not lib.g_app_info_launch(info, None, None, None):
                raise ValueError("GIO could not launch this application")
            return
        ids = lib.g_desktop_app_info_list_actions(info)
        names = []
        for i in range(32):
            if not ids or not ids[i]:
                break
            if re.fullmatch(rb"[A-Za-z0-9_.-]{1,48}", ids[i]):
                names.append(ids[i].decode())
        if action is None:
            return names
        if action not in names:
            raise ValueError("App action unavailable. Check the app again.")
        allowed()
        lib.g_desktop_app_info_launch_action(info, action.encode(), None)
    finally:
        lib.g_object_unref(info)


def resolve(rows, name):
    exact = [row for row in rows if row[0].casefold() == name.casefold()]
    if not exact:
        exact = [row for row in rows if row[1].casefold() == name.casefold()]
    return exact[0] if len(exact) == 1 else None
