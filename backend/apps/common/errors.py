"""Uniform API error format (docs/05).

Every error response is::

    {"error": {"code": "...", "message": "...", "fields": {...}, ...extras}}

Services raise :class:`ApiError` subclasses (or DRF's APIException). DRF's built-in
exceptions are translated here so views never hand-roll error JSON.
"""

from __future__ import annotations

from typing import Any

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.http import Http404
from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler


class ApiError(exceptions.APIException):
    """Base error raised by services. Subclasses set code/status_code."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "BUSINESS_RULE"
    default_detail = "Request could not be processed."

    def __init__(
        self,
        message: str | None = None,
        *,
        code: str | None = None,
        fields: dict[str, list[str]] | None = None,
        **extra: Any,
    ) -> None:
        self.code = code or self.default_code
        self.message = message or self.default_detail
        self.fields = fields or {}
        self.extra = extra
        super().__init__(detail=self.message, code=self.code)


class ValidationFailed(ApiError):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "VALIDATION_ERROR"
    default_detail = "Please correct the highlighted fields."


class BusinessRuleError(ApiError):
    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    default_code = "BUSINESS_RULE"
    default_detail = "This action violates a business rule."

    def __init__(self, rule: str, message: str | None = None, **extra: Any) -> None:
        extra.setdefault("rule", rule)
        super().__init__(
            message or _RULE_MESSAGES.get(rule, rule.replace("_", " ").title()), **extra
        )


class SlotTakenError(ApiError):
    status_code = status.HTTP_409_CONFLICT
    default_code = "SLOT_TAKEN"
    default_detail = "That slot was just taken. Pick one of the alternatives."

    def __init__(self, message: str | None = None, alternatives: list[dict] | None = None) -> None:
        super().__init__(message, alternatives=alternatives or [])


class VersionConflict(ApiError):
    status_code = status.HTTP_409_CONFLICT
    default_code = "VERSION_CONFLICT"
    default_detail = "This record changed since you loaded it. Reload and retry."


class Unauthenticated(ApiError):
    status_code = status.HTTP_401_UNAUTHORIZED
    default_code = "UNAUTHENTICATED"
    default_detail = "Invalid credentials."


class NotFound(ApiError):
    status_code = status.HTTP_404_NOT_FOUND
    default_code = "NOT_FOUND"
    default_detail = "Not found."


class Forbidden(ApiError):
    status_code = status.HTTP_403_FORBIDDEN
    default_code = "FORBIDDEN"
    default_detail = "You do not have permission to do that."


_RULE_MESSAGES = {
    "MACHINE_OUT_OF_SERVICE": "This machine is out of service.",
    "OPERATOR_ON_LEAVE": "This operator is on leave.",
    "TRAVEL_INFEASIBLE": "There is not enough travel time between jobs.",
    "OVERPAYMENT": "Payment exceeds the outstanding balance.",
    "TOOL_ALREADY_OUT": "This tool is already checked out.",
    "MACHINE_HARD_STOP": "This machine is past its service hard stop.",
    "MAX_BOOKING_HOURS": "Estimated hours exceed the maximum per booking; split into two bookings.",
    "BOOKING_IN_PAST": "Booking window cannot start in the past without a reason.",
    "OTP_INVALID": "The confirmation code is incorrect or expired.",
    "INSUFFICIENT_STOCK": "Not enough stock available.",
    "DISPUTE_REASON_REQUIRED": "A reason of at least 10 characters is required.",
    "OPERATOR_INACTIVE": "This operator is not active.",
    "MACHINE_TYPE_MISMATCH": "The machine or implement does not match this service.",
    "IMPLEMENT_REQUIRED": "This service needs an implement of the matching type.",
    "IMPLEMENT_NOT_REQUIRED": "This service does not use an implement.",
    "OPERATOR_REQUIRED": "This service needs an operator.",
    "OPERATOR_NOT_REQUIRED": "This service does not use an operator.",
    "OUTSIDE_WORKDAY": "The job must fit inside workday hours.",
    "BOOKING_ALREADY_ASSIGNED": "This booking already has an active assignment.",
    "BOOKING_NOT_ASSIGNABLE": "This booking cannot be assigned in its current status.",
    "INVALID_WINDOW": "The work window is invalid (end must be after start).",
    "BOOKING_LOCKED": "Cancel the active assignment before changing the window.",
    "SERVICE_NOT_SCHEDULABLE": "This service is not scheduled through bookings.",
}


def _error_body(
    code: str,
    message: str,
    fields: dict[str, Any] | None = None,
    **extra: Any,
) -> dict[str, Any]:
    error: dict[str, Any] = {"code": code, "message": message}
    if fields:
        error["fields"] = fields
    error.update(extra)
    return {"error": error}


def _flatten_fields(detail: Any, prefix: str = "") -> dict[str, list[str]]:
    """Turn DRF's nested serializer errors into {field: [messages]}."""
    out: dict[str, list[str]] = {}
    if isinstance(detail, dict):
        for key, value in detail.items():
            name = f"{prefix}.{key}" if prefix else str(key)
            if isinstance(value, (dict, list)):
                nested = _flatten_fields(value, name)
            else:
                nested = {name: [str(value)]}
            out.update(nested)
    elif isinstance(detail, list):
        if prefix:
            out[prefix] = [str(item) for item in detail]
        else:
            out["non_field_errors"] = [str(item) for item in detail]
    else:
        out[prefix or "non_field_errors"] = [str(detail)]
    return out


def exception_handler(exc: Exception, context: dict[str, Any]) -> Response | None:
    """DRF EXCEPTION_HANDLER: docs/05 error envelope for every failure."""
    if isinstance(exc, ApiError):
        body = _error_body(exc.code, exc.message, exc.fields or None, **exc.extra)
        return Response(body, status=exc.status_code)

    if isinstance(exc, Http404):
        exc = exceptions.NotFound()
    elif isinstance(exc, DjangoPermissionDenied):
        exc = exceptions.PermissionDenied()

    response = drf_exception_handler(exc, context)
    if response is None:
        return None

    if isinstance(exc, exceptions.ValidationError):
        fields = _flatten_fields(exc.detail)
        body = _error_body("VALIDATION_ERROR", "Please correct the highlighted fields.", fields)
    elif isinstance(exc, exceptions.NotAuthenticated):
        body = _error_body(
            "UNAUTHENTICATED", "Authentication credentials were not provided or are invalid."
        )
    elif isinstance(exc, exceptions.AuthenticationFailed):
        body = _error_body("UNAUTHENTICATED", "Invalid credentials.")
    elif isinstance(exc, exceptions.PermissionDenied):
        body = _error_body("FORBIDDEN", "You do not have permission to do that.")
    elif isinstance(exc, exceptions.NotFound):
        body = _error_body("NOT_FOUND", "Not found.")
    elif isinstance(exc, exceptions.Throttled):
        body = _error_body("THROTTLED", f"Too many requests. Try again in {exc.wait} seconds.")
    else:
        detail = getattr(exc, "detail", None)
        message = str(detail) if detail else "Request failed."
        body = _error_body("ERROR", message)
    response.data = body
    return response
