"""
Showing the panel from Nuke, Maya or Houdini: one window, kept above the application's main window and shown again
when the menu is picked a second time.
"""

from __future__ import annotations

from typing import Any

_window: Any = None


def _houdini_main_window() -> Any:
    try:
        import hou  # type: ignore[import-not-found]

        return hou.qt.mainWindow()
    except Exception:  # not Houdini, or Houdini without its UI
        return None


def main_window() -> Any:
    """The application's main window, or ``None`` (the panel then stands alone)."""
    houdini = _houdini_main_window()
    if houdini is not None:
        return houdini
    from studiohub_panel.qt import QtWidgets

    app = QtWidgets.QApplication.instance()
    if app is None:
        return None
    for widget in app.topLevelWidgets():
        # Maya's main window is named; Nuke's is the main window that is a QMainWindow.
        if widget.objectName() == "MayaWindow":
            return widget
    for widget in app.topLevelWidgets():
        if isinstance(widget, QtWidgets.QMainWindow) and widget.isVisible():
            return widget
    return None


def show() -> Any:
    global _window
    from studiohub_panel.panel import Panel
    from studiohub_panel.qt import QtCore

    if _window is None:
        _window = Panel(main_window())
        _window.setWindowFlags(_window.windowFlags() | QtCore.Qt.Window)
        _window.resize(720, 560)
    _window.show()
    _window.raise_()
    _window.activateWindow()
    return _window
