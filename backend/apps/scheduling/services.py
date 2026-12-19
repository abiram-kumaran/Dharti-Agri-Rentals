"""Scheduling services.

P0 bootstrap only defines the contract used by the race test skeleton. Person A (PA)
implements the allocator, manual assignment, group bookings, priority overrides and
weather hold here. Business rules live in services; the DB EXCLUDE constraints are the
final guard (see apps/common/errors.py SlotTakenError).
"""

from __future__ import annotations

from datetime import datetime

from apps.common.errors import SlotTakenError

__all__ = ["SlotTakenError", "confirm_assignment"]


def confirm_assignment(
    *,
    booking,
    machine,
    operator,
    implement=None,
    work_start: datetime,
    work_end: datetime,
    actor=None,
    manual: bool = False,
):
    """Create a CONFIRMED Assignment for ``booking`` after app-level checks.

    Intended contract (docs/02 concurrency model, docs/04 §4.2):
      1. ``@transaction.atomic``
      2. Lock machine/implement rows ordered by id, then the operator row (SELECT FOR UPDATE).
      3. Lock booking row; re-check availability, types, leave, workday, travel.
      4. INSERT Assignment(work_period=[start,end), blocked_period=±HANDLING_BUFFER_MIN).
      5. Catch IntegrityError on no_machine_overlap / no_implement_overlap /
         no_operator_overlap → raise SlotTakenError(alternatives=...).
    Not implemented in P0 — PA owns this.
    """
    raise NotImplementedError("PA: scheduling.confirm_assignment lands with the scheduling slice")
