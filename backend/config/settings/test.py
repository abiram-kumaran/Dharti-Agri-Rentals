"""Pytest settings: real PostgreSQL (constraints/triggers must be exercised)."""

from .base import *  # noqa: F403

DEBUG = False
ALLOWED_HOSTS = ["testserver", "localhost"]
SECRET_KEY = "test-only-secret-key-with-enough-length-for-hs256-signing-0123456789"  # noqa: S105
MIDDLEWARE = [m for m in MIDDLEWARE if "whitenoise" not in m]  # noqa: F405
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
# Keep logs quiet during tests; override with LOG_LEVEL=DEBUG when diagnosing.
LOG_LEVEL = "WARNING"
