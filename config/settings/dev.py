"""Development settings: DEBUG on, SQLite by default (or DATABASE_URL)."""

from .base import *  # noqa: F401,F403

DEBUG = True
ALLOWED_HOSTS = ["*"]
