"""
The release this build is and the environment it runs in, for ``GET /api/v1/info/version/`` (CR-66).
"""

from config.env import settings

#: ``git describe --tags`` of the build (the ``APP_VERSION`` build argument); "" when unknown.
APP_VERSION = settings.app_version.strip()

#: ``DJANGO_ENV``: local, docker, testing, ci or production.
APP_ENVIRONMENT = settings.environment.value
