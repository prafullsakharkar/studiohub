"""
The public version endpoint names the release the build is (CR-66).

``APP_VERSION`` (``git describe --tags``) is baked into the images as a build argument and served by
``GET /api/v1/info/version/``; the sign-in page shows it. A build without it names no version
(before CR-66 it said "1.0.0" whatever was deployed). The environment is ``DJANGO_ENV``.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from django.test import override_settings
from rest_framework.test import APIClient

from config.env import Settings
from config.env import settings as env_settings

ROOT = Path(__file__).resolve().parents[6]
URL = "/api/v1/info/version/"


def fetch() -> tuple[int, dict[str, str]]:
    """An anonymous GET of the route, as the sign-in page sends it: (status, body)."""
    res = APIClient().get(URL)
    return int(res.status_code), dict(res.json())  # pyright: ignore[reportAny]


@pytest.mark.django_db
class TestVersionInfo:
    @override_settings(APP_VERSION="v4.32.0", APP_ENVIRONMENT="production")
    def test_it_names_the_release_and_the_environment(self) -> None:
        assert fetch() == (200, {"version": "v4.32.0", "environment": "production"})

    @override_settings(APP_VERSION="v4.32.0-2-gabc1234", APP_ENVIRONMENT="docker")
    def test_a_build_between_releases_says_so(self) -> None:
        assert fetch()[1]["version"] == "v4.32.0-2-gabc1234"

    @override_settings(APP_VERSION="")
    def test_a_build_without_a_version_names_none(self) -> None:
        _, data = fetch()

        assert data["version"] == ""
        assert data["environment"] == env_settings.environment.value  # DJANGO_ENV

    def test_anyone_may_read_it_and_it_holds_nothing_else(self) -> None:
        status, data = fetch()

        assert status == 200
        assert set(data) <= {"version", "environment", "commit"}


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
    for key in [*BASE_ENV, "APP_VERSION"]:
        monkeypatch.delenv(key, raising=False)
    for key, value in {**BASE_ENV, **extra}.items():
        monkeypatch.setenv(key, value)
    return Settings(_env_file=None)  # pyright: ignore[reportCallIssue]


class TestSetting:
    def test_unset_is_empty(self, monkeypatch: pytest.MonkeyPatch) -> None:
        assert build(monkeypatch).app_version == ""

    def test_the_environment_sets_it(self, monkeypatch: pytest.MonkeyPatch) -> None:
        assert build(monkeypatch, APP_VERSION="v4.32.0").app_version == "v4.32.0"


class TestImages:
    """Every image built from the django Dockerfile can carry the release."""

    def test_both_final_stages_take_the_build_argument_after_their_last_layer(self) -> None:
        text = (ROOT / "infrastructure/docker/django/Dockerfile").read_text()
        stages = text.split("\nFROM ")
        finals = {stage.split()[2]: stage for stage in stages[1:] if " AS " in stage.split("\n")[0]}
        for name in ("worker", "app"):
            stage = finals[name]
            assert 'ARG APP_VERSION=""' in stage and "ENV APP_VERSION=${APP_VERSION}" in stage, name
            # Last: a new version must not rebuild the layers above it.
            assert "RUN " not in stage[stage.index("ARG APP_VERSION") :], name

    def test_compose_passes_it_to_every_django_build(self) -> None:
        builds = _django_builds()
        assert len(builds) >= 4
        for build_spec in builds:
            assert build_spec.get("args", {}).get("APP_VERSION") == "${APP_VERSION:-}"


def _django_builds() -> list[dict[str, dict[str, str]]]:
    """The ``build`` blocks of compose.prod.yml that use the django Dockerfile."""
    compose: dict[str, dict[str, dict[str, object]]] = yaml.safe_load(  # pyright: ignore[reportAny]
        (ROOT / "infrastructure/compose/compose.prod.yml").read_text()
    )
    builds: list[dict[str, dict[str, str]]] = []
    for service in compose["services"].values():
        build_spec = service.get("build")
        if not isinstance(build_spec, dict):
            continue
        typed: dict[str, dict[str, str]] = build_spec  # pyright: ignore[reportUnknownVariableType]
        if "django/Dockerfile" in str(typed.get("dockerfile", "")):
            builds.append(typed)
    return builds
