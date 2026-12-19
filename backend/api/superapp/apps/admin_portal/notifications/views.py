"""The bell's panel, its poll, marking read, and the Notifications page.

Every view is the signed-in person's own: the admin's sign-in check first (``admin_site.admin_view``), then only
``request.user``'s rows (another person's id answers 404). Changes are POSTs with the CSRF token.

    notifications/              NotificationsPage: count cards, the list, pages of 20
    notifications/panel/        the bell's popover body (htmx, loaded when it first opens)
    notifications/poll/         the bell's state; 304 while nothing changed (ETag: unread and the newest id). Asked
                                every 30 s while the tab is visible, as a live region (X-UI-Live, ui/htmx.py): it
                                doesn't keep an idle session alive
    notifications/<id>/read/    POST: mark one read (a row opened)
    notifications/<id>/dismiss/ POST: remove one (the × on a row; the panel or the page again, without it)
    notifications/read/         POST: mark all read
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from django.contrib import messages
from django.core.paginator import Paginator
from django.http import HttpResponse, HttpResponseRedirect
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404
from django.template.loader import render_to_string
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils.translation import gettext, gettext_lazy
from django.views.decorators.cache import never_cache
from django.views.decorators.http import condition, require_GET, require_POST

from ..ui.htmx import add_trigger, fragment_of, is_htmx
from ..ui.pages import Action
from ..ui.views import UIPage
from . import services
from .models import Kind, Notification

if TYPE_CHECKING:
    from django.http import HttpRequest

PER_PAGE = 20
PANEL_ROWS = 20
NEW_TOASTS = 3  # at most this many toasts for one poll
NOTIFIED_EVENT = "ui-notified"  # HX-Trigger: the bell swings (js/components/notifications.js)


def kind_of(request: HttpRequest) -> str:
    """The kind asked for (?kind=), "" for all or anything unknown."""
    kind = request.GET.get("kind", "")
    return kind if kind in Kind.values else ""


def count_cards(counts: dict[str, int], current: str) -> list[dict[str, Any]]:
    """All · Action required · Updates, with their numbers and the chosen one."""
    cards = [("", gettext_lazy("All"), counts["all"]),
             (Kind.ACTION_REQUIRED, gettext_lazy("Action required"), counts["action_required"]),
             (Kind.UPDATE, gettext_lazy("Updates"), counts["update"])]  # fmt: skip
    return [{"kind": kind, "label": label, "count": count, "current": kind == current} for kind, label, count in cards]


def _mine(request: HttpRequest) -> Any:
    return Notification.objects.for_user(request.user)


class NotificationsPage(UIPage):
    """Every notification of the signed-in person, newest first (unread "action required" on top)."""

    title = gettext_lazy("Notifications")
    permission = None  # everyone the admin lets in sees their own
    template_name = "notifications/page.html"

    def get_actions(self) -> list[Action]:
        if not _mine(self.request).unread().exists():
            return []
        return [
            Action(
                label=gettext_lazy("Mark all as read"),
                href=reverse("admin:notifications_read_all"),
                icon="check",
                post=True,
                token=get_token(self.request),
            )
        ]

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        kind = kind_of(self.request)
        mine = _mine(self.request)
        page = Paginator(mine.of_kind(kind).needing_action_first(), PER_PAGE).get_page(self.request.GET.get("p"))
        context.update(
            kind=kind,
            cards=count_cards(mine.counts(), kind),
            page_obj=page,
            notifications=page.object_list,
        )
        return context


def _panel(request: HttpRequest, state: services.BellState | None = None) -> TemplateResponse:
    """The bell's popover body: the count cards and the newest 20 of the chosen kind (with the bell's new state out
    of band after a change)."""
    kind = kind_of(request)
    counts = _mine(request).counts()
    context = {
        "kind": kind,
        "cards": count_cards(counts, kind),
        "unread": counts["unread"],
        "notifications": services.recent(request.user, kind=kind or None, limit=PANEL_ROWS),
        "state": state,
    }
    return TemplateResponse(request, "notifications/panel.html", context)


@never_cache
@require_GET
@fragment_of(lambda request: reverse("admin:notifications"))
def panel_view(request: HttpRequest) -> HttpResponse:
    """GET: the bell's popover body (htmx); opened as a page of its own, the Notifications page."""
    return _panel(request)


def _poll_etag(request: HttpRequest) -> str:
    return services.bell_state(request).etag


def _since(request: HttpRequest) -> int | None:
    """The newest id the page already knows, from the ETag it sends ("<unread>-<latest>"); None when it sends none
    (then nothing counts as new: no toasts for what was there before)."""
    sent = request.headers.get("If-None-Match", "").strip().removeprefix("W/").strip('"')
    try:
        return int(sent.rpartition("-")[2])
    except ValueError:
        return None


@never_cache
@require_GET
@condition(etag_func=_poll_etag)
def poll_view(request: HttpRequest) -> HttpResponse:
    """The bell's state (304 while it is the one the page has). Changed: the bell's dot and label, and a toast for
    each new unread one (out of band), and the ui-notified event when there are new ones."""
    state = services.bell_state(request)
    since = _since(request)
    new = [] if since is None else list(_mine(request).unread().filter(pk__gt=since).order_by("-id")[:NEW_TOASTS])
    html = render_to_string("notifications/poll.html", {"state": state, "new": new}, request=request)
    response = HttpResponse(html)
    if new:
        add_trigger(response, NOTIFIED_EVENT, {"unread": state.unread})
    return response


def _answer(request: HttpRequest, notification: Notification | None = None) -> HttpResponse:
    """After marking read: htmx gets the bell's new state out of band (and the row, read); a fetch() gets 204; a form
    goes back to the Notifications page."""
    if is_htmx(request):
        state = services.fresh_bell_state(request.user)
        context = {"state": state, "notification": notification, "oob": True}
        return HttpResponse(render_to_string("notifications/read.html", context, request=request))
    if request.headers.get("X-UI-Notification") == "read":
        return HttpResponse(status=204)
    return HttpResponseRedirect(reverse("admin:notifications"))


@require_POST
def read_view(request: HttpRequest, pk: int) -> HttpResponse:
    """POST: mark one of the person's notifications read (another person's: 404)."""
    notification = get_object_or_404(_mine(request), pk=pk)
    services.mark_read(request.user, ids=[notification.pk])
    notification.refresh_from_db(fields=["read_at"])
    return _answer(request, notification)


@require_POST
def dismiss_view(request: HttpRequest, pk: int) -> HttpResponse:
    """POST: remove one of the person's notifications (another person's: 404). From the panel (htmx, panel=1) the
    panel again, with the bell's new state; from the page (htmx follows the redirect) or a form, the page again."""
    notification = get_object_or_404(_mine(request), pk=pk)
    services.dismiss(request.user, [notification.pk])
    if is_htmx(request) and request.POST.get("panel"):
        return _panel(request, state=services.fresh_bell_state(request.user))
    kind = kind_of(request)
    return HttpResponseRedirect(reverse("admin:notifications") + (f"?kind={kind}" if kind else ""))


@require_POST
def read_all_view(request: HttpRequest) -> HttpResponse:
    """POST: mark all of the person's notifications read (from the panel: the panel again, all read)."""
    services.mark_read(request.user)
    if is_htmx(request) and request.POST.get("panel"):
        return _panel(request, state=services.fresh_bell_state(request.user))
    if not is_htmx(request):
        messages.success(request, gettext("All marked as read"))
    return _answer(request)
