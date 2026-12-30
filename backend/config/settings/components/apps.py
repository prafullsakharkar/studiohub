"""
Installed applications.
"""

DJANGO_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Required by Django for ExclusionConstraint (masterdata contract overlap rule);
    # without it `manage.py migrate` fails with postgres.E005 on any database.
    "django.contrib.postgres",
]

THIRD_PARTY_APPS = [
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "drf_spectacular",
    "django_filters",
    "corsheaders",
]

LOCAL_APPS = [
    # Foundation
    "apps.core",
    "apps.identity",
    "apps.settings",
    "apps.audit",
    "apps.production",
    # New apps
    "apps.deliveries",
    "apps.publishing",
    "apps.scheduling",
    "apps.masterdata",
    "apps.notifications",
    "apps.rendering",
]

INSTALLED_APPS = (
    DJANGO_APPS
    + THIRD_PARTY_APPS
    + LOCAL_APPS
    + [
        "django.contrib.admin",
    ]
)
