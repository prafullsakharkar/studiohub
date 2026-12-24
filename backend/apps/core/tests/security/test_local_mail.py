"""
Local settings print mail to the console unless ``LOCAL_MAIL_SMTP`` sends it through the ``EMAIL_*`` server (the dev
stack's Mailpit, ``compose.dev.yml``). Each case imports the settings in a fresh process: ``local.py`` extends
lists ``base.py`` shares with the settings this test runs under.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[4]
PRINT = "import config.settings.local as s; d = s.MAILERS['default']; print(d['BACKEND'], d.get('OPTIONS', {}).get('host'))"


def _mailer(**env):
    run = subprocess.run(
        [sys.executable, "-c", PRINT],
        cwd=BACKEND,
        env={
            **{k: v for k, v in os.environ.items() if k != "LOCAL_MAIL_SMTP"},
            "DJANGO_ENV": "testing",
            **env,
        },
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    return run.stdout.strip().splitlines()[-1]


@pytest.mark.parametrize("value", ["", "false"], ids=["unset", "false"])
def test_the_console_by_default(value):
    env = {"LOCAL_MAIL_SMTP": value} if value else {}
    assert _mailer(**env) == "django.core.mail.backends.console.EmailBackend None"


def test_the_email_server_when_asked():
    assert _mailer(LOCAL_MAIL_SMTP="true", EMAIL_HOST="mailpit") == (
        "django.core.mail.backends.smtp.EmailBackend mailpit"
    )
