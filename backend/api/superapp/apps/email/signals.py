"""Signals other apps listen to. `email_received(sender=Email, email=<Email>)` fires once per stored email."""
from django.dispatch import Signal

email_received = Signal()
