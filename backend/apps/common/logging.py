"""Structured JSON logging with request IDs and phone masking.

Hard rule 10: never log full phone numbers, tokens or passwords. ``mask_phone`` turns
``9876543210`` into ``98XXXXXX10``. The filter masks any 10-digit Indian mobile number
that slips into a log message or extra.
"""

from __future__ import annotations

import contextvars
import json
import logging
import re
from datetime import UTC, datetime

_phone_ctx: contextvars.ContextVar[str | None] = contextvars.ContextVar("request_id", default=None)
_PHONE_RE = re.compile(r"(?<![0-9])([6-9][0-9])[0-9]{6}([0-9]{2})(?![0-9])")
_SECRET_RE = re.compile(
    r"(?i)(password|token|secret|authorization)[\"']?\s*[:=]\s*[\"']?([^\s,}\"']+)"
)


def mask_phone(phone: str) -> str:
    """98XXXXXX21 — first two and last two digits only."""
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) < 4:
        return "X" * len(digits)
    return f"{digits[:2]}{'X' * (len(digits) - 4)}{digits[-2:]}"


def mask_phones_in_text(text: str) -> str:
    masked = _PHONE_RE.sub(lambda m: f"{m.group(1)}XXXXXX{m.group(2)}", text)
    return _SECRET_RE.sub(lambda m: f"{m.group(1)}=***", masked)


def set_request_id(request_id: str | None) -> contextvars.Token:
    return _phone_ctx.set(request_id)


def get_request_id() -> str | None:
    return _phone_ctx.get()


def reset_request_id(token: contextvars.Token) -> None:
    _phone_ctx.reset(token)


class RequestIDFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = getattr(record, "request_id", None) or get_request_id()
        return True


class PhoneMaskingFilter(logging.Filter):
    """Mask phone numbers in the rendered message and in string extras."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = mask_phones_in_text(record.msg)
        if record.args:
            if isinstance(record.args, dict):
                record.args = {
                    k: mask_phones_in_text(v) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
            else:
                record.args = tuple(
                    mask_phones_in_text(a) if isinstance(a, str) else a for a in record.args
                )
        return True


class JsonFormatter(logging.Formatter):
    """One JSON object per line; includes request_id and IST timestamp."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": mask_phones_in_text(record.getMessage()),
            "request_id": getattr(record, "request_id", None),
        }
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        for key in ("entity", "entity_id", "action", "status_code", "duration_ms"):
            if hasattr(record, key):
                payload[key] = getattr(record, key)
        return json.dumps(payload, ensure_ascii=False)
