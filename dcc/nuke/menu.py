"""Nuke: StudioHub > My Work in the main menu. Put this folder on NUKE_PATH (see dcc/README.md)."""

import os
import sys

import nuke  # type: ignore[import-not-found]

# The package sits next to this folder; NUKE_PATH puts only this folder on sys.path.
for _folder in nuke.pluginPath():
    _parent = os.path.dirname(os.path.normpath(_folder))
    if os.path.isfile(os.path.join(_parent, "studiohub_panel", "__init__.py")) and _parent not in sys.path:
        sys.path.append(_parent)


def _show():
    from studiohub_panel.hosts import show

    show()


nuke.menu("Nuke").addCommand("StudioHub/My Work", _show)
