"""
Local development settings.
"""

from importlib.util import find_spec

from .base import *

DEBUG = True  # pyright: ignore[reportConstantRedefinition]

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
