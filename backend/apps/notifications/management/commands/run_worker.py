"""Long-running outbox worker + hourly timed scans (no Celery/Redis, docs/02).

Usage: ``python manage.py run_worker [--once] [--poll-seconds 2] [--batch-size 20]``.
Uses ``SELECT ... FOR UPDATE SKIP LOCKED`` so multiple workers can run safely; writes a
heartbeat to AppSetting ``WORKER_HEARTBEAT`` read by ``GET /api/v1/health``.
"""

from __future__ import annotations

import logging
import signal
import time
from datetime import timedelta

from apps.accounts.services import record_worker_heartbeat
from apps.notifications import worker
from django.core.management.base import BaseCommand
from django.db import close_old_connections, connection
from django.utils import timezone

logger = logging.getLogger("dharti.worker")

SCAN_INTERVAL_SECONDS = 3600


class Command(BaseCommand):
    help = "Send outbox messages (SKIP LOCKED) and run hourly service/tool/reminder scans."

    def add_arguments(self, parser):
        parser.add_argument(
            "--once",
            action="store_true",
            help="Process one outbox drain + one scan pass, then exit (tests/CI).",
        )
        parser.add_argument("--poll-seconds", type=float, default=2.0)
        parser.add_argument("--batch-size", type=int, default=20)
        parser.add_argument("--scan-interval", type=int, default=SCAN_INTERVAL_SECONDS)

    def handle(self, *args, **options):
        once = options["once"]
        poll = max(0.1, options["poll_seconds"])
        batch_size = max(1, options["batch_size"])
        scan_interval = max(1, options["scan_interval"])
        stopping = {"stop": False}

        def _stop(signum, frame):  # pragma: no cover - signal path
            stopping["stop"] = True

        try:
            signal.signal(signal.SIGTERM, _stop)
            signal.signal(signal.SIGINT, _stop)
        except ValueError:  # pragma: no cover - not main thread
            pass

        next_scan = None
        while not stopping["stop"]:
            if not connection.in_atomic_block:
                close_old_connections()
            try:
                sent = worker.process_outbox(batch_size=batch_size)
                if sent["processed"]:
                    self.stdout.write(
                        f"outbox processed={sent['processed']} sent={sent['sent']} "
                        f"failed={sent['failed']} dead={sent['dead']}"
                    )
                now = timezone.now()
                if next_scan is None or now >= next_scan:
                    scans = worker.run_hourly_scans(now=now)
                    record_worker_heartbeat()
                    next_scan = now + timedelta(seconds=scan_interval)
                    if any(scans.values()):
                        self.stdout.write(
                            "scans " + " ".join(f"{k}={v}" for k, v in sorted(scans.items()))
                        )
            except Exception:  # pragma: no cover - keep the worker alive
                logger.exception("worker_loop_error")
                if once:
                    raise
            if once or stopping["stop"]:
                break
            sleep_for = poll
            time.sleep(sleep_for)
