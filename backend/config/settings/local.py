"""
Local development settings.
"""

from importlib.util import find_spec

from config.env import settings as env_settings

from .base import *

DEBUG = True  # pyright: ignore[reportConstantRedefinition]

# Mail is printed to the console, unless LOCAL_MAIL_SMTP sends it to the EMAIL_* server (the dev stack's Mailpit).
if not env_settings.local_mail_smtp:
    MAILERS = {"default": {"BACKEND": "django.core.mail.backends.console.EmailBackend"}}  # pyright: ignore[reportConstantRedefinition]

INTERNAL_IPS = [
    "127.0.0.1",
]
# The debug toolbar is a dev dependency: the Docker image (installed without the dev group) runs these
# settings under `make up` without it.
DEBUG_TOOLBAR = find_spec("debug_toolbar") is not None

if DEBUG_TOOLBAR:
    INSTALLED_APPS += [  # pyright: ignore[reportConstantRedefinition]
        "debug_toolbar",
    ]

    MIDDLEWARE.insert(
        0,
        "debug_toolbar.middleware.DebugToolbarMiddleware",
    )
