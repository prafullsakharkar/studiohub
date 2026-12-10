"""Qt from the application: PySide6 (newer Nuke, Maya and Houdini) or PySide2 (older ones)."""

from __future__ import annotations

try:
    from PySide6 import QtCore, QtGui, QtWidgets  # noqa: F401
except ImportError:  # pragma: no cover - the older applications
    from PySide2 import QtCore, QtGui, QtWidgets  # type: ignore[no-redef]  # noqa: F401
