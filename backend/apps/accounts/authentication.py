"""JWT authentication that restricts SUSPENDED/TERMINATED accounts to Notifications only."""

from __future__ import annotations

import re

from rest_framework_simplejwt.authentication import JWTAuthentication

# Exact API paths a SUSPENDED or TERMINATED employee is allowed to access.
ALLOWED_RESTRICTED_PATHS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^/api/v1/auth/me$"),
    re.compile(r"^/api/v1/auth/refresh$"),
    re.compile(r"^/api/v1/auth/login$"),
    re.compile(r"^/api/v1/notifications/me$"),
    re.compile(r"^/api/v1/notifications/me/\d+/ack$"),
    re.compile(r"^/api/v1/health$"),
    re.compile(r"^/api/v1/features$"),
)


def is_user_restricted(user: object) -> bool:
    return getattr(user, "employment_status", "ACTIVE") in {"SUSPENDED", "TERMINATED"}


def is_restricted_path_allowed(path: str) -> bool:
    return any(pattern.match(path) for pattern in ALLOWED_RESTRICTED_PATHS)


class RestrictedAwareJWTAuthentication(JWTAuthentication):
    """Blocks suspended/terminated users from every API except auth/me & own notifications."""

    def authenticate(self, request):
        result = super().authenticate(request)
        if result is None:
            return None
        user, token = result
        if is_user_restricted(user) and not is_restricted_path_allowed(request.path):
            from apps.common.errors import Forbidden

            status_label = getattr(user, "employment_status", "RESTRICTED").lower()
            raise Forbidden(
                f"Your account is {status_label}. Only the Notifications tab is accessible "
                "until you are reinstated.",
                code="ACCOUNT_RESTRICTED",
            )
        return user, token
