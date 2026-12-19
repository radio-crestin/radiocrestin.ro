"""The bell's tag (themes/base/templates/ui/shell/notifications.html): its numbers, read with the shell's other
values."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from django import template
from django.urls import NoReverseMatch, reverse

from ..ui.shell import held

if TYPE_CHECKING:
    from ..notifications.services import BellState

register = template.Library()


@dataclass(frozen=True)
class Bell:
    state: BellState
    panel_url: str
    poll_url: str


@register.simple_tag(takes_context=True)
def notification_bell(context: Any) -> Bell | None:
    """The signed-in person's bell (its state and the URLs it asks), or None where the top bar draws no bell: nobody
    signed in or not let into the admin, an account held to its own pages (ui/shell.py), or an admin site without
    the notifications' URLs (another AdminSite drawn with this theme)."""
    request = context.get("request")
    user = getattr(request, "user", None)
    if request is None or user is None or not user.is_authenticated or not user.is_staff or held(request):
        return None
    current_app = getattr(request, "current_app", None)
    try:
        panel_url = reverse("admin:notifications_panel", current_app=current_app)
        poll_url = reverse("admin:notifications_poll", current_app=current_app)
    except NoReverseMatch:
        return None
    from ..notifications.services import bell_state  # noqa: PLC0415 - models: imported once the apps are ready

    return Bell(state=bell_state(request), panel_url=panel_url, poll_url=poll_url)


@register.simple_tag
def sample_notifications() -> dict[str, Any]:
    """Sample rows and count cards for the component gallery (ui/gallery/sections/notifications.html): never saved."""
    from datetime import timedelta  # noqa: PLC0415

    from django.utils import timezone  # noqa: PLC0415
    from django.utils.translation import gettext as _  # noqa: PLC0415

    from ..notifications.models import Kind, Level, Notification  # noqa: PLC0415
    from ..notifications.views import count_cards  # noqa: PLC0415

    now = timezone.now()
    here = reverse("admin:ui_gallery") + "#g-notifications"
    rows = [
        Notification(pk=1, kind=Kind.ACTION_REQUIRED, level=Level.CRITICAL, title=_("Payout failed"),
                     body=_("The bank refused the payout of €1,240.00 EUR. Update the bank details to send it again."),
                     link=here, created_at=now - timedelta(minutes=5)),
        Notification(pk=2, title=_("Export ready"), body=_("Your export of 844 customers is ready to download."),
                     link=here, created_at=now - timedelta(hours=2)),
        Notification(pk=3, title=_("Import finished"), body=_("1,204 orders were imported, 3 were skipped."),
                     created_at=now - timedelta(days=1), read_at=now),
    ]  # fmt: skip
    return {"rows": rows, "cards": count_cards({"all": 3, "action_required": 1, "update": 2}, "")}
