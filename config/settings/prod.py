"""Production settings: DEBUG off, PostgreSQL via DATABASE_URL."""

from .base import *  # noqa: F401,F403

import environ

env = environ.Env()
environ.Env.read_env(BASE_DIR / ".env")

DEBUG = False
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])

# Fail loudly in production if no secret key is provided.
SECRET_KEY = env("SECRET_KEY")

# Production is expected to run on PostgreSQL; make that the documented default.
_DATABASE_URL = env(
    "DATABASE_URL",
    default="postgres://erp_user:erp_password@localhost:5432/erp_db",
)

import dj_database_url  # noqa: E402

DATABASES = {"default": dj_database_url.parse(_DATABASE_URL, conn_max_age=600)}
