"""Simulate two windows of the same browser on a test display."""
import sys
from pathlib import Path
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk

folder = Path(sys.argv[1])
windows = []


def changed(notebook, child, page, index):
    (folder / "selected").write_text(f"{index}:{page}")


for index in range(2):
    window = Gtk.Window(title=f"Window {index} - Chromium")
    window.set_wmclass("chromium", "Chromium")
    window.set_default_size(520, 300)
    notebook = Gtk.Notebook()
    for number in range(3):
        notebook.append_page(Gtk.Label(label="Content"), Gtk.Label(label=f"Tab {index}.{number}"))
    notebook.connect("switch-page", changed, index)
    window.add(notebook)
    window.show_all()
    windows.append(window)

(folder / "ready").touch()
Gtk.main()
