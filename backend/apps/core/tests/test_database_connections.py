"""
How long a PostgreSQL connection is kept between requests (CR-64).

Under ASGI (uvicorn, ``start-prod.sh``) Django does not reuse a request's connection, so with
``CONN_MAX_AGE`` 600 every request left one open for ten minutes: 36 page loads held 50, and two
passes exhausted PostgreSQL (``too many clients already``), so the token refresh answered 500.
``DB_CONN_MAX_AGE`` sets the lifetime; the ASGI launcher sets 0 unless the environment says otherwise.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
from django.conf import settings as django_settings
from pydantic import ValidationError

from config.env import Settings
from config.env import settings as env_settings

ROOT = Path(__file__).resolve().parents[4]
LAUNCHER = ROOT / "infrastructure" / "docker" / "django" / "start-prod.sh"

BASE_ENV = {
    "DJANGO_SECRET_KEY": "x" * 50,
    "DB_NAME": "n",
    "DB_USER": "u",
    "DB_PASSWORD": "p",
    "DB_HOST": "db",
    "REDIS_HOST": "cache",
    "EMAIL_HOST": "mail",
    "CELERY_BROKER_URL": "redis://:pw@cache:6379/0",
    "CELERY_RESULT_BACKEND": "redis://:pw@cache:6379/1",
}


def build(monkeypatch: pytest.MonkeyPatch, **extra: str) -> Settings:
    for key in [*BASE_ENV, "DB_CONN_MAX_AGE"]:
        monkeypatch.delenv(key, raising=False)
    for key, value in {**BASE_ENV, **extra}.items():
        monkeypatch.setenv(key, value)
    return Settings(_env_file=None)  # pyright: ignore[reportCallIssue]


class TestSetting:
    def test_default_keeps_the_former_lifetime(self, monkeypatch: pytest.MonkeyPatch) -> None:
        assert build(monkeypatch).db_conn_max_age == 600

    @pytest.mark.parametrize("value", ["0", "60"])
    def test_the_environment_sets_it(self, monkeypatch: pytest.MonkeyPatch, value: str) -> None:
        assert build(monkeypatch, DB_CONN_MAX_AGE=value).db_conn_max_age == int(value)

    def test_a_negative_lifetime_is_refused(self, monkeypatch: pytest.MonkeyPatch) -> None:
        with pytest.raises(ValidationError):
            _ = build(monkeypatch, DB_CONN_MAX_AGE="-1")

    def test_databases_follow_it(self) -> None:
        default: dict[str, object] = django_settings.DATABASES["default"]  # pyright: ignore[reportAny]
        if default["ENGINE"] == "django.db.backends.sqlite3":
            pytest.skip("persistent connections are set for PostgreSQL only")
        assert default["CONN_MAX_AGE"] == env_settings.db_conn_max_age


def _run_launcher(tmp_path: Path, **env: str) -> str:
    """Run start-prod.sh with stand-ins: ``python`` does nothing, ``uvicorn`` prints the lifetime it was given."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _ = (bin_dir / "python").write_text("#!/bin/sh\nexit 0\n")
    _ = (bin_dir / "uvicorn").write_text(
        '#!/bin/sh\necho "DB_CONN_MAX_AGE=${DB_CONN_MAX_AGE-unset}"\n'
    )
    for stub in bin_dir.iterdir():
        stub.chmod(0o755)
    result = subprocess.run(
        ["sh", str(LAUNCHER)],
        env={"PATH": f"{bin_dir}{os.pathsep}/usr/bin{os.pathsep}/bin", **env},
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    return result.stdout.strip().splitlines()[-1]


@pytest.mark.skipif(not LAUNCHER.exists(), reason="the launcher is not in this checkout")
class TestLauncher:
    def test_the_asgi_server_closes_connections_after_each_request(self, tmp_path: Path) -> None:
        assert _run_launcher(tmp_path) == "DB_CONN_MAX_AGE=0"

    def test_the_environment_still_wins(self, tmp_path: Path) -> None:
        assert _run_launcher(tmp_path, DB_CONN_MAX_AGE="30") == "DB_CONN_MAX_AGE=30"
