"""Account services: settings updates (with audit) and worker heartbeat."""

from __future__ import annotations

from typing import Any

from apps.accounts.selectors import invalidate_setting
from apps.common.audit import audit
from apps.common.errors import ValidationFailed
from apps.common.permissions import require_role
from django.db import transaction


@transaction.atomic
def update_settings(actor: object, changes: dict[str, Any]) -> dict[str, Any]:
    """OWNER-only config update. Locks the AppSetting rows, validates keys, audits changes.

    Writes the whole set in one transaction; unknown keys are rejected (no silent typos).
    """
    require_role(actor, "OWNER")
    from apps.accounts.models import AppSetting

    if not isinstance(changes, dict) or not changes:
        raise ValidationFailed(
            "No settings provided.", fields={"settings": ["Send at least one key."]}
        )
    keys = list(changes.keys())
    rows = list(AppSetting.objects.select_for_update().filter(key__in=keys).order_by("key"))
    found = {row.key for row in rows}
    unknown = [k for k in keys if k not in found]
    if unknown:
        raise ValidationFailed(
            "Unknown setting key.",
            fields={k: ["Unknown setting."] for k in unknown},
        )
    before: dict[str, Any] = {}
    after: dict[str, Any] = {}
    for row in rows:
        before[row.key] = row.value
        row.value = changes[row.key]
        after[row.key] = row.value
    AppSetting.objects.bulk_update(rows, ["value"])
    for key in keys:
        invalidate_setting(key)
    audit(actor, "AppSetting", "config", "UPDATE", before=before, after=after)
    return after


def record_worker_heartbeat() -> None:
    from apps.accounts.models import AppSetting
    from django.utils import timezone

    AppSetting.objects.update_or_create(
        key="WORKER_HEARTBEAT",
        defaults={
            "value": timezone.now().isoformat(),
            "description": "Last time run_worker checked in (system managed)",
        },
    )


def _validate_employee_fields(
    *, name: str | None = None, phone: str | None = None, password: str | None = None
) -> dict[str, Any]:
    import re

    errors: dict[str, list[str]] = {}
    cleaned: dict[str, Any] = {}
    if name is not None:
        clean_name = name.strip()
        if len(clean_name) < 2 or len(clean_name) > 80:
            errors["name"] = ["Name must be between 2 and 80 characters."]
        cleaned["name"] = clean_name
    if phone is not None:
        clean_phone = phone.strip()
        if not re.fullmatch(r"[6-9][0-9]{9}", clean_phone):
            errors["phone"] = ["Enter a valid 10-digit Indian mobile number."]
        cleaned["phone"] = clean_phone
    if password is not None:
        if len(password) < 8:
            errors["password"] = ["Password must be at least 8 characters."]
        cleaned["password"] = password
    if errors:
        raise ValidationFailed(fields=errors)
    return cleaned


@transaction.atomic
def create_manager(actor: object, *, name: str, phone: str, password: str):
    """OWNER-only: create a new MANAGER login account."""
    require_role(actor, "OWNER")
    from apps.accounts.models import Role, User

    cleaned = _validate_employee_fields(name=name, phone=phone, password=password)
    if User.objects.filter(phone=cleaned["phone"]).exists():
        raise ValidationFailed(fields={"phone": ["A user with this phone number already exists."]})
    manager = User.objects.create_user(
        phone=cleaned["phone"],
        name=cleaned["name"],
        password=cleaned["password"],
        role=Role.MANAGER,
        is_active=True,
    )
    audit(
        actor,
        "user",
        manager.pk,
        "CREATE_MANAGER",
        after={"name": manager.name, "phone": manager.phone, "role": manager.role},
    )
    return manager


@transaction.atomic
def update_manager(
    actor: object,
    user_id: int,
    *,
    name: str | None = None,
    is_active: bool | None = None,
    password: str | None = None,
):
    """OWNER-only: update a MANAGER account (name, active state, optional password reset)."""
    require_role(actor, "OWNER")
    from apps.accounts.models import Role, User
    from apps.common.errors import NotFound

    manager = User.objects.select_for_update().filter(pk=user_id, role=Role.MANAGER).first()
    if manager is None:
        raise NotFound("Manager not found.")
    before = {"name": manager.name, "is_active": manager.is_active}
    cleaned = _validate_employee_fields(
        name=name if name is not None else None,
        password=password if password else None,
    )
    update_fields: list[str] = []
    if "name" in cleaned:
        manager.name = cleaned["name"]
        update_fields.append("name")
    if is_active is not None:
        manager.is_active = bool(is_active)
        update_fields.append("is_active")
    if "password" in cleaned:
        manager.set_password(cleaned["password"])
        update_fields.append("password")
    if update_fields:
        manager.save(update_fields=update_fields)
    audit(
        actor,
        "user",
        manager.pk,
        "UPDATE_MANAGER",
        before=before,
        after={"name": manager.name, "is_active": manager.is_active},
    )
    return manager


@transaction.atomic
def create_operator_employee(
    actor: object,
    *,
    name: str,
    hourly_wage: Any = 0,
    home_village_id: int | None = None,
    phone: str | None = None,
    password: str | None = None,
):
    """OWNER or MANAGER: create an Operator profile (+ optional OPERATOR login user)."""
    require_role(actor, "OWNER", "MANAGER")
    from decimal import Decimal, InvalidOperation

    from apps.accounts.models import Role, User
    from apps.catalog import services as catalog_services
    from apps.farmers import selectors as farmer_selectors

    cleaned = _validate_employee_fields(name=name)
    try:
        wage = Decimal(str(hourly_wage if hourly_wage not in (None, "") else "0"))
    except InvalidOperation as exc:
        raise ValidationFailed(fields={"hourly_wage": ["Enter a valid hourly wage."]}) from exc
    if wage < 0:
        raise ValidationFailed(fields={"hourly_wage": ["Hourly wage cannot be negative."]})

    village = None
    if home_village_id is not None:
        village = farmer_selectors.get_village(home_village_id)
        if village is None:
            raise ValidationFailed(fields={"home_village_id": ["Village not found."]})

    linked_user = None
    raw_phone = (phone or "").strip()
    if raw_phone:
        cred = _validate_employee_fields(phone=raw_phone, password=password or "")
        if User.objects.filter(phone=cred["phone"]).exists():
            raise ValidationFailed(
                fields={"phone": ["A user with this phone number already exists."]}
            )
        linked_user = User.objects.create_user(
            phone=cred["phone"],
            name=cleaned["name"],
            password=cred["password"],
            role=Role.OPERATOR,
            is_active=True,
        )

    operator = catalog_services.create_operator(
        name=cleaned["name"],
        hourly_wage=wage,
        home_village=village,
        user=linked_user,
        actor=actor,
    )
    return operator


@transaction.atomic
def update_operator_employee(
    actor: object,
    operator_id: int,
    *,
    name: str | None = None,
    hourly_wage: Any = None,
    home_village_id: Any = ...,
    is_active: bool | None = None,
):
    """OWNER or MANAGER: update an Operator profile and sync linked user active state."""
    require_role(actor, "OWNER", "MANAGER")
    from decimal import Decimal, InvalidOperation

    from apps.catalog import services as catalog_services
    from apps.farmers import selectors as farmer_selectors

    operator = catalog_services.get_operator_or_404(operator_id)
    changes: dict[str, Any] = {}
    if name is not None:
        changes["name"] = _validate_employee_fields(name=name)["name"]
    if hourly_wage is not None:
        try:
            wage = Decimal(str(hourly_wage))
        except InvalidOperation as exc:
            raise ValidationFailed(fields={"hourly_wage": ["Enter a valid hourly wage."]}) from exc
        if wage < 0:
            raise ValidationFailed(fields={"hourly_wage": ["Hourly wage cannot be negative."]})
        changes["hourly_wage"] = wage
    if home_village_id is not ...:
        if home_village_id is None:
            changes["home_village"] = None
        else:
            village = farmer_selectors.get_village(home_village_id)
            if village is None:
                raise ValidationFailed(fields={"home_village_id": ["Village not found."]})
            changes["home_village"] = village
    if is_active is not None:
        changes["is_active"] = bool(is_active)

    operator = catalog_services.update_operator(operator, actor=actor, **changes)
    if is_active is not None and operator.user_id is not None:
        operator.user.is_active = bool(is_active)
        operator.user.save(update_fields=["is_active"])
    return operator


@transaction.atomic
def create_mechanic(actor: object, *, name: str, phone: str, password: str):
    """OWNER or MANAGER: create a new MECHANIC login account."""
    require_role(actor, "OWNER", "MANAGER")
    from apps.accounts.models import Role, User

    cleaned = _validate_employee_fields(name=name, phone=phone, password=password)
    if User.objects.filter(phone=cleaned["phone"]).exists():
        raise ValidationFailed(fields={"phone": ["A user with this phone number already exists."]})
    mechanic = User.objects.create_user(
        phone=cleaned["phone"],
        name=cleaned["name"],
        password=cleaned["password"],
        role=Role.MECHANIC,
        is_active=True,
    )
    audit(
        actor,
        "user",
        mechanic.pk,
        "CREATE_MECHANIC",
        after={"name": mechanic.name, "phone": mechanic.phone, "role": mechanic.role},
    )
    return mechanic


@transaction.atomic
def update_mechanic(
    actor: object,
    user_id: int,
    *,
    name: str | None = None,
    password: str | None = None,
):
    """OWNER or MANAGER: edit a MECHANIC account (name, optional password reset)."""
    require_role(actor, "OWNER", "MANAGER")
    from apps.accounts.models import Role, User
    from apps.common.errors import NotFound

    mechanic = User.objects.select_for_update().filter(pk=user_id, role=Role.MECHANIC).first()
    if mechanic is None:
        raise NotFound("Mechanic not found.")
    before = {"name": mechanic.name, "employment_status": mechanic.employment_status}
    cleaned = _validate_employee_fields(
        name=name if name is not None else None,
        password=password if password else None,
    )
    update_fields: list[str] = []
    if "name" in cleaned:
        mechanic.name = cleaned["name"]
        update_fields.append("name")
    if "password" in cleaned:
        mechanic.set_password(cleaned["password"])
        update_fields.append("password")
    if update_fields:
        mechanic.save(update_fields=update_fields)
    audit(
        actor,
        "user",
        mechanic.pk,
        "UPDATE_MECHANIC",
        before=before,
        after={"name": mechanic.name, "employment_status": mechanic.employment_status},
    )
    return mechanic


@transaction.atomic
def set_employee_status(
    actor: object,
    *,
    target_user_id: int,
    status: str,
    message: str,
):
    """Suspend, terminate, or reactivate an employee and send EMPLOYEE_STATUS notification.

    RBAC:
    - OWNER can act on MANAGER, OPERATOR, MECHANIC.
    - MANAGER can act on OPERATOR, MECHANIC only (403 on MANAGER or OWNER).
    """
    require_role(actor, "OWNER", "MANAGER")
    from apps.accounts.models import EmploymentStatus, Role, User
    from apps.common.errors import Forbidden, NotFound
    from apps.notifications.services import enqueue

    next_status = (status or "").strip().upper()
    if next_status not in EmploymentStatus.values:
        raise ValidationFailed(fields={"status": ["Use ACTIVE, SUSPENDED, or TERMINATED."]})
    clean_msg = (message or "").strip()
    if len(clean_msg) < 5:
        raise ValidationFailed(
            fields={"message": ["Provide a message of at least 5 characters for the employee."]}
        )

    target = User.objects.select_for_update().filter(pk=target_user_id).first()
    if target is None or target.role not in {Role.MANAGER, Role.OPERATOR, Role.MECHANIC}:
        raise NotFound("Employee account not found.")

    actor_role = getattr(actor, "role", None)
    if target.pk == getattr(actor, "pk", None):
        raise ValidationFailed(fields={"status": ["You cannot suspend or terminate yourself."]})
    if actor_role == Role.MANAGER and target.role not in {Role.OPERATOR, Role.MECHANIC}:
        raise Forbidden("Managers can only suspend or terminate operators and mechanics.")

    before = {
        "employment_status": target.employment_status,
        "is_active": target.is_active,
        "status_reason": target.status_reason,
    }
    target.employment_status = next_status
    target.status_reason = "" if next_status == EmploymentStatus.ACTIVE else clean_msg
    # Both SUSPENDED and TERMINATED keep login enabled ONLY for the Notifications tab;
    # RestrictedAwareJWTAuthentication + HasRole block every other endpoint with 403 until ACTIVE.
    target.is_active = True
    target.save(update_fields=["employment_status", "status_reason", "is_active"])

    # Sync linked Operator active state so scheduler skips suspended/terminated ops.
    op_profile = getattr(target, "operator_profile", None)
    if op_profile is not None:
        op_profile.is_active = next_status == EmploymentStatus.ACTIVE
        op_profile.save(update_fields=["is_active"])

    actor_name = getattr(actor, "name", "Admin")
    enqueue(
        "EMPLOYEE_STATUS",
        farmer=None,
        payload={
            "employee_name": target.name,
            "status_label": next_status,
            "actor_name": actor_name,
            "message": clean_msg,
        },
        phone=target.phone,
    )
    audit(
        actor,
        "user",
        target.pk,
        f"STATUS_{next_status}",
        before=before,
        after={
            "employment_status": target.employment_status,
            "is_active": target.is_active,
            "status_reason": target.status_reason,
        },
        reason=clean_msg,
    )
    return target


@transaction.atomic
def grant_employee_leave(
    actor: object,
    *,
    target_user_id: int,
    start: str,
    end: str,
    reason: str,
) -> dict[str, Any]:
    """Grant leave to an employee and send an EMPLOYEE_LEAVE notification.

    RBAC:
    - OWNER can grant leave to MANAGER, OPERATOR, or MECHANIC.
    - MANAGER can grant leave to OPERATOR or MECHANIC only (403 on MANAGER/OWNER).
    If the employee has an Operator profile, reuses ``catalog.services.add_unavailability``
    so the PostgreSQL GiST exclusion constraint blocks overlap and the schedule is replanned.
    """
    require_role(actor, "OWNER", "MANAGER")
    from apps.accounts.models import Role, User
    from apps.catalog import services as catalog_services
    from apps.common.errors import Forbidden, NotFound
    from apps.notifications.services import enqueue
    from apps.scheduling.allocator import ZONE
    from django.utils import timezone
    from django.utils.dateparse import parse_datetime

    clean_reason = (reason or "").strip()
    if not clean_reason:
        raise ValidationFailed(fields={"reason": ["Give a reason for the leave."]})
    start_dt = parse_datetime(str(start or ""))
    end_dt = parse_datetime(str(end or ""))
    if start_dt is None or end_dt is None:
        raise ValidationFailed(fields={"period": ["Enter valid start and end date/times."]})
    if timezone.is_naive(start_dt):
        start_dt = timezone.make_aware(start_dt)
    if timezone.is_naive(end_dt):
        end_dt = timezone.make_aware(end_dt)
    if start_dt >= end_dt:
        raise ValidationFailed(fields={"period": ["Leave must end after it starts."]})

    target = User.objects.filter(pk=target_user_id).first()
    if target is None or target.role not in {Role.MANAGER, Role.OPERATOR, Role.MECHANIC}:
        raise NotFound("Employee account not found.")

    actor_role = getattr(actor, "role", None)
    if actor_role == Role.MANAGER and target.role not in {Role.OPERATOR, Role.MECHANIC}:
        raise Forbidden("Managers can only grant leave to operators and mechanics.")

    op_profile = getattr(target, "operator_profile", None)
    if op_profile is not None:
        catalog_services.add_unavailability(
            op_profile,
            period=(start_dt, end_dt),
            reason=clean_reason,
            actor=actor,
        )

    start_text = start_dt.astimezone(ZONE).strftime("%d-%m-%Y %I:%M %p")
    end_text = end_dt.astimezone(ZONE).strftime("%d-%m-%Y %I:%M %p")
    actor_name = getattr(actor, "name", "Management")
    enqueue(
        "EMPLOYEE_LEAVE",
        farmer=None,
        payload={
            "employee_name": target.name,
            "start_text": start_text,
            "end_text": end_text,
            "actor_name": actor_name,
            "reason": clean_reason,
        },
        phone=target.phone,
    )
    audit(
        actor,
        "user",
        target.pk,
        "EMPLOYEE_LEAVE",
        after={
            "employee": target.name,
            "role": target.role,
            "start": start_dt.isoformat(),
            "end": end_dt.isoformat(),
            "replanned": op_profile is not None,
        },
        reason=clean_reason,
    )
    return {
        "user_id": target.pk,
        "name": target.name,
        "role": target.role,
        "start": start_dt.isoformat(),
        "end": end_dt.isoformat(),
        "reason": clean_reason,
        "replanned": op_profile is not None,
    }


__all__ = [
    "create_manager",
    "create_mechanic",
    "create_operator_employee",
    "grant_employee_leave",
    "record_worker_heartbeat",
    "set_employee_status",
    "update_manager",
    "update_mechanic",
    "update_operator_employee",
    "update_settings",
]
