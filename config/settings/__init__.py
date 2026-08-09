import os

# ``DJANGO_ENV`` selects which settings module is active:
#   dev  -> SQLite (or DATABASE_URL if set), DEBUG on
#   prod -> PostgreSQL expected, DEBUG off
_mode = os.environ.get("DJANGO_ENV", "dev").strip().lower()

if _mode == "prod":
    from .prod import *  # noqa: F401,F403
else:
    from .dev import *  # noqa: F401,F403
