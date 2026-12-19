"""Flush all data and reseed demo reference data in seconds (docs/07, demo safety net).

Uses Django's ``flush`` (TRUNCATE, so the ledger row trigger does not fire) and then
re-applies AppSetting defaults + seed_demo, because flush also clears migration-seeded rows.
"""

from __future__ import annotations

from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import connection


class Command(BaseCommand):
    help = "Flush the database and reseed deterministic demo data."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--no-seed", action="store_true", help="Only flush, do not reseed.")

    def handle(self, *args, **options) -> None:
        with connection.cursor() as cursor:
            # If called inside an open transaction (tests), clear deferred FK trigger events
            # so TRUNCATE is allowed; harmless in autocommit.
            cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
        call_command("flush", interactive=False, verbosity=0)
        # Reset identity sequences on domain tables that use IDENTITY (TRUNCATE ... RESTART IDENTITY
        # already does this for Django-managed tables; invoice_no_seq is separate).
        with connection.cursor() as cursor:
            cursor.execute("ALTER SEQUENCE IF EXISTS invoice_no_seq RESTART WITH 1")
        if options["no_seed"]:
            self.stdout.write(self.style.SUCCESS("demo_reset: flushed"))
            return
        call_command("seed_demo", verbosity=1)
        self.stdout.write(self.style.SUCCESS("demo_reset: flushed and reseeded"))
