"""
Database configuration.
"""

from config.env import settings

DATABASES = {
    "default": {
        **settings.database,
    }
}

if DATABASES["default"].get("ENGINE") != "django.db.backends.sqlite3":
    # Persistent connections are a PostgreSQL optimization; SQLite uses
    # thread-local file connections instead. DB_CONN_MAX_AGE (default 600); the ASGI launcher sets 0 (CR-64).
    DATABASES["default"].update(
        {
            "CONN_MAX_AGE": settings.db_conn_max_age,
            "CONN_HEALTH_CHECKS": True,
        }
    )
