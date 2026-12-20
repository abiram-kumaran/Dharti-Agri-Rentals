"""Message outbox read helpers + wa.me manual-send URL builder."""

from __future__ import annotations

from urllib.parse import quote

from apps.notifications.models import Outbox
from django.db.models import QuerySet


def list_outbox(
    *,
    status: str | None = None,
    template_code: str | None = None,
    phone: str | None = None,
) -> QuerySet[Outbox]:
    qs = Outbox.objects.select_related("farmer__village").order_by("-created_at", "-message_id")
    if status:
        qs = qs.filter(status=status)
    if template_code:
        qs = qs.filter(template_code=template_code)
    if phone:
        qs = qs.filter(phone=phone)
    return qs


def list_notifications_for_user(
    *,
    user,
    status: str | None = None,
) -> QuerySet[Outbox]:
    """Strictly role-scoped notification inbox with independent per-user read state.

    - OWNER / MANAGER: notifications addressed to their own phone (incl. EMPLOYEE_STATUS/LEAVE),
      plus operational escalations (MECHANIC_ALERT, AREA_DISPUTE). Never sees another
      employee's private EMPLOYEE_STATUS or EMPLOYEE_LEAVE notice.
    - MECHANIC: ONLY MECHANIC_ALERT, EMPLOYEE_STATUS, EMPLOYEE_LEAVE for their own phone.
    - OPERATOR: ONLY EMPLOYEE_STATUS, EMPLOYEE_LEAVE for their own phone.
    - SUSPENDED / TERMINATED: ONLY personal EMPLOYEE_STATUS and EMPLOYEE_LEAVE.
    """
    from apps.notifications.models import NotificationReceipt
    from django.db.models import Exists, OuterRef, Q

    role = getattr(user, "role", None)
    phone = getattr(user, "phone", "")
    employment_status = getattr(user, "employment_status", "ACTIVE")
    if employment_status in {"SUSPENDED", "TERMINATED"}:
        # While suspended or terminated, show ONLY personal status/leave notices.
        q = Q(phone=phone, template_code__in=["EMPLOYEE_STATUS", "EMPLOYEE_LEAVE"])
    elif role in {"OWNER", "MANAGER"}:
        q = Q(phone=phone) | Q(template_code__in=["MECHANIC_ALERT", "AREA_DISPUTE"])
    elif role == "MECHANIC":
        q = Q(
            phone=phone,
            template_code__in=["MECHANIC_ALERT", "EMPLOYEE_STATUS", "EMPLOYEE_LEAVE"],
        )
    elif role == "OPERATOR":
        q = Q(phone=phone, template_code__in=["EMPLOYEE_STATUS", "EMPLOYEE_LEAVE"])
    else:
        return Outbox.objects.none()

    receipt_subq = NotificationReceipt.objects.filter(user=user, outbox=OuterRef("pk"))
    qs = (
        Outbox.objects.filter(q)
        .annotate(user_acked=Exists(receipt_subq))
        .order_by("-created_at", "-message_id")
    )
    if status == Outbox.Status.PENDING:
        qs = qs.filter(user_acked=False)
    elif status == Outbox.Status.SENT:
        qs = qs.filter(user_acked=True)
    elif status:
        qs = qs.filter(status=status)
    return qs


def list_mechanic_alerts(
    *,
    phone: str,
    status: str | None = None,
) -> QuerySet[Outbox]:
    """Return ONLY MECHANIC_ALERT rows sent to this specific mechanic's phone."""
    qs = Outbox.objects.filter(
        phone=phone,
        template_code="MECHANIC_ALERT",
    ).order_by("-created_at", "-message_id")
    if status:
        qs = qs.filter(status=status)
    return qs


def get_outbox(message_id) -> Outbox | None:
    return Outbox.objects.select_related("farmer__village").filter(pk=message_id).first()


def build_wa_url(phone: str, text: str) -> str:
    """Click-to-chat URL used for manual sends on the Messages screen (docs/05)."""
    digits = "".join(ch for ch in str(phone) if ch.isdigit())
    if len(digits) == 10:
        digits = f"91{digits}"
    return f"https://wa.me/{digits}?text={quote(text, safe='')}"


def wa_url_for(outbox: Outbox) -> str:
    return build_wa_url(outbox.phone, outbox.rendered_text)


__all__ = [
    "build_wa_url",
    "get_outbox",
    "list_mechanic_alerts",
    "list_notifications_for_user",
    "list_outbox",
    "wa_url_for",
]
