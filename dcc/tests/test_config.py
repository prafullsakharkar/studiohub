"""Where the address and the token are kept."""

from __future__ import annotations

import json
import os
import stat
import sys

import pytest

from studiohub_panel import config


@pytest.fixture
def where(tmp_path, monkeypatch):
    target = tmp_path / "home" / ".studiohub" / "panel.json"
    monkeypatch.setenv("STUDIOHUB_PANEL_CONFIG", str(target))
    monkeypatch.delenv("STUDIOHUB_URL", raising=False)
    return target


def test_nothing_saved_yet(where):
    assert config.load() == {"url": "", "token": ""}


def test_the_studio_may_give_the_address(where, monkeypatch):
    monkeypatch.setenv("STUDIOHUB_URL", "https://studiohub.example")
    assert config.load() == {"url": "https://studiohub.example", "token": ""}
    config.save("https://other.example", "t")
    assert config.load()["url"] == "https://other.example", "what the artist saved wins"


@pytest.mark.skipif(sys.platform.startswith("win"), reason="POSIX modes")
def test_saved_readable_by_the_user_only(where):
    config.save("https://studiohub.example", "secret")
    assert json.loads(where.read_text()) == {"url": "https://studiohub.example", "token": "secret"}
    assert stat.S_IMODE(os.stat(str(where)).st_mode) == 0o600
    assert stat.S_IMODE(os.stat(str(where.parent)).st_mode) == 0o700
    assert [p.name for p in where.parent.iterdir()] == ["panel.json"], "no temporary file left behind"


def test_sign_out_keeps_the_address(where):
    config.save("https://studiohub.example", "secret")
    config.forget()
    assert config.load() == {"url": "https://studiohub.example", "token": ""}


def test_a_broken_file_reads_as_nothing(where):
    where.parent.mkdir(parents=True)
    where.write_text("{not json")
    assert config.load() == {"url": "", "token": ""}
    where.write_text("[1, 2]")
    assert config.load() == {"url": "", "token": ""}
