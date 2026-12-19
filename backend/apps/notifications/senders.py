"""Pluggable outbox senders (hard rule 9: no runtime external network calls).

``ConsoleSender`` is the default: it logs the message (phone masked) and reports success.
A real WhatsApp/SMS integration can be dropped in by adding a sender class with ``send`` and
pointing ``NOTIFICATION_SENDER`` at its dotted path.
"""

from __future__ import annotations

import importlib
import logging
import os

from apps.common.logging import mask_phone

logger = logging.getLogger("dharti.notifications")

DEFAULT_SENDER = "apps.notifications.senders.ConsoleSender"


class BaseSender:
    def send(self, outbox) -> None:  # pragma: no cover - interface
        raise NotImplementedError


class ConsoleSender(BaseSender):
    """Default sender: writes the delivery to the console/log, never touches the network."""

    def send(self, outbox) -> None:
        logger.info(
            "outbox_sent id=%s template=%s phone=%s channel=%s text=%s",
            outbox.pk,
            outbox.template_code,
            mask_phone(outbox.phone),
            outbox.channel,
            outbox.rendered_text.replace("\n", " | "),
        )


def get_sender() -> BaseSender:
    """Return the configured sender instance (default ConsoleSender)."""
    path = os.environ.get("NOTIFICATION_SENDER", DEFAULT_SENDER)
    module_path, _, class_name = path.rpartition(".")
    try:
        module = importlib.import_module(module_path)
        sender_cls = getattr(module, class_name)
    except (ImportError, AttributeError):
        logger.warning("notification_sender_unavailable path=%s fallback=ConsoleSender", path)
        return ConsoleSender()
    return sender_cls()


__all__ = ["BaseSender", "ConsoleSender", "get_sender"]
