"""``manage.py forward_audit_events [--loop SECONDS]``: send the audit trail's outbox to syslog / the SIEM
(``SUPERAPP_AUDIT_FORWARDING``). Once by default; ``--loop`` keeps running (a sidecar), retrying after failures."""

import time

from django.core.management.base import BaseCommand, CommandError

from ...audit.forwarding import config, forward_all


class Command(BaseCommand):
    help = "Forward pending audit events to the syslog server / SIEM in SUPERAPP_AUDIT_FORWARDING."

    def add_arguments(self, parser):
        parser.add_argument("--loop", type=float, metavar="SECONDS", help="Keep running, looking every SECONDS.")

    def handle(self, *args, **options):
        if config() is None:
            raise CommandError("SUPERAPP_AUDIT_FORWARDING is not set: nothing to forward to.")
        interval = options["loop"]
        while True:
            try:
                sent = forward_all()
            except OSError as exc:
                if not interval:
                    raise CommandError(f"Forwarding failed, the events stay queued: {exc}") from exc
                self.stderr.write(f"Forwarding failed, retrying in {interval:g} s: {exc}")
            else:
                if sent or not interval:
                    self.stdout.write(f"{sent} audit event(s) forwarded.")
            if not interval:
                return
            time.sleep(interval)
