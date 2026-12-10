"""
Where the panel keeps StudioHub's address and the artist's token: ``~/.studiohub/panel.json``, readable only by them.

``STUDIOHUB_URL`` gives the address before anyone types it (a studio sets it in the launcher), and
``STUDIOHUB_PANEL_CONFIG`` moves the file.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path


def path() -> Path:
    custom = os.environ.get("STUDIOHUB_PANEL_CONFIG")
    return Path(custom) if custom else Path.home() / ".studiohub" / "panel.json"


def load() -> dict:
    """``{"url", "token"}``; empty strings when nothing is saved."""
    saved: dict = {}
    try:
        with open(str(path()), encoding="utf-8") as handle:
            data = json.load(handle)
        if isinstance(data, dict):
            saved = data
    except (OSError, ValueError):
        saved = {}
    return {
        "url": str(saved.get("url") or os.environ.get("STUDIOHUB_URL", "")),
        "token": str(saved.get("token") or ""),
    }


def save(url: str, token: str) -> None:
    """Written to a new file only the user can read, then moved over the old one."""
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(str(target.parent), 0o700)
    except OSError:
        pass
    fd, temporary = tempfile.mkstemp(dir=str(target.parent), prefix=".panel-", suffix=".json")
    try:
        # mkstemp makes the file readable and writable by the user only
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump({"url": url, "token": token}, handle)
        os.replace(temporary, str(target))
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def forget() -> None:
    """Sign out: the token goes, the address stays."""
    url = load()["url"]
    save(url, "")
