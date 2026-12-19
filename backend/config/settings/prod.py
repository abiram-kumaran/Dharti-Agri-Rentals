"""Demo/production-like settings: Django serves the built SPA on one port."""

from .base import *  # noqa: F403

DEBUG = env_bool("DJANGO_DEBUG", default=False)  # noqa: F405
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = False  # JWT API + public queue page; no session auth needed
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS")  # noqa: F405
