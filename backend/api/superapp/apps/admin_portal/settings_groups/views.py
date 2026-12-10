"""The Settings page (``/portal/settings/``): every settings group the user may see, grouped under their headings,
each opened in place; a search across them; a Save per group, handed to the change handler (changes.py)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from urllib.parse import urlencode

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.mail import EmailMessage, get_connection
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from . import changes
from .forms import CLEAR_PREFIX, build_form
from .registry import group_by_key, visible_groups
from .versions import version_of

if TYPE_CHECKING:
    from django import forms

    from .models import SettingsGroup

TEMPLATE = "admin_portal/settings_groups/page.html"
MAIL_TEST_ACTION = "settings.mail_test"


def page_link(*open_keys: str, query: str = "") -> str:
    """The Settings page with these groups open (and scrolled to the first one)."""
    params = {key: value for key, value in (("q", query), ("open", ",".join(open_keys))) if value}
    found = reverse("admin:settings")
    if params:
        found += f"?{urlencode(params)}"
    if open_keys:
        found += f"#{open_keys[0]}"
    return found


def _matches(group: type[SettingsGroup], words: list[str]) -> bool:
    texts = [group.label(), str(group.settings_description), str(group.settings_section)]
    for name in group.settings_fields or group.value_fields():
        field = group._meta.get_field(name)
        texts += [str(field.verbose_name), str(field.help_text)]
    haystack = " ".join(texts).casefold()
    return all(word in haystack for word in words)


def _fields(form: forms.ModelForm) -> list[dict[str, Any]]:
    """The form's fields, each secret one with its "Remove" box beside it."""
    rows = []
    for bound in form:
        if bound.name.startswith(CLEAR_PREFIX):
            continue
        clear_name = f"{CLEAR_PREFIX}{bound.name}"
        rows.append({"field": bound, "clear": form[clear_name] if clear_name in form.fields else None})
    return rows


def _entry(
    request: HttpRequest, group: type[SettingsGroup], open_keys: set[str], bound: dict[str, forms.ModelForm]
) -> dict[str, Any]:
    from .models import MailSettings  # noqa: PLC0415

    key = group.key()
    form = bound.get(key) or build_form(group, request, group.load())
    instance = form.instance
    states = [state for state in (instance.state(), changes.handler().state(request, group)) if state]
    return {
        "key": key,
        "label": group.label(),
        "description": group.settings_description,
        "icon": group.settings_icon,
        "states": states,
        "form": form,
        "fields": _fields(form),
        "may_change": group.may_change(request.user),
        "open": key in open_keys or key in bound,
        # Only once someone saved it: the row made after migrate has a time too, but nobody chose those values.
        "changed_at": instance.changed_at if version_of(group._meta.label) else None,
        "mail_test": group is MailSettings and group.may_change(request.user),
    }


def render_page(
    request: HttpRequest, admin_site: Any, bound: dict[str, forms.ModelForm] | None = None, status: int = 200
) -> TemplateResponse:
    bound = bound or {}
    groups = visible_groups(request.user)
    if not groups:
        raise PermissionDenied
    query = request.GET.get("q", "").strip()
    words = query.casefold().split()
    open_keys = {key for key in request.GET.get("open", "").split(",") if key}
    if words:
        groups = [group for group in groups if _matches(group, words)]
        open_keys |= {group.key() for group in groups}
    sections: list[dict[str, Any]] = []
    for group in groups:
        title = str(group.settings_section)
        if not sections or sections[-1]["title"] != title:
            sections.append({"title": title, "groups": []})
        sections[-1]["groups"].append(_entry(request, group, open_keys, bound))
    context = {
        **admin_site.each_context(request),
        "title": _("Settings"),
        "sections": sections,
        "query": query,
        "open_keys": ",".join(sorted(open_keys)),
    }
    request.current_app = admin_site.name
    return TemplateResponse(request, TEMPLATE, context, status=status)


def _group_or_404(request: HttpRequest, key: str) -> type[SettingsGroup]:
    group = group_by_key(key)
    if group is None or not group.is_shown() or not group.may_view(request.user):
        raise Http404
    return group


def settings_page_view(admin_site: Any):
    """GET: the page (sign-in and staff check by the admin site; then at least one group the user may see)."""

    def view(request: HttpRequest) -> HttpResponse:
        return render_page(request, admin_site)

    return admin_site.admin_view(view)


def settings_save_view(admin_site: Any):
    """POST settings/<key>/: save one group (through the change handler), or show the page with its problems."""

    @require_POST
    def view(request: HttpRequest, key: str) -> HttpResponse:
        group = _group_or_404(request, key)
        if not group.may_change(request.user):
            raise PermissionDenied
        before = group.load()
        form = build_form(group, request, group.load(), data=request.POST)
        query = request.POST.get("q", "")
        if not form.is_valid():
            messages.error(request, _("%(group)s was not saved: check the fields below.") % {"group": group.label()})
            return render_page(request, admin_site, bound={key: form}, status=400)
        after = form.save(commit=False)
        changed = [name for name in group.value_fields() if getattr(before, name) != getattr(after, name)]
        if not changed:
            messages.info(request, _("Nothing changed in %(group)s.") % {"group": group.label()})
        else:
            change = changes.SettingsChange(group=group, before=before, after=after, changed=changed, request=request)
            outcome = changes.handler().submit(change)
            if outcome.message:
                (messages.success if outcome.applied else messages.info)(request, outcome.message)
        return HttpResponseRedirect(page_link(key, query=query))

    return admin_site.admin_view(view)


def mail_test_view(admin_site: Any):
    """POST settings/mail/test/: a test mail to the signed-in user, through the project's mail backend."""
    from ..audit import Result, record  # noqa: PLC0415

    @require_POST
    def view(request: HttpRequest) -> HttpResponse:
        from .models import MailSettings  # noqa: PLC0415

        group = _group_or_404(request, MailSettings.key())
        if not group.may_change(request.user):
            raise PermissionDenied
        to = getattr(request.user, "email", "")
        if not to:
            messages.error(request, _("Your account has no email address to send the test mail to."))
            return HttpResponseRedirect(page_link(group.key()))
        site = admin_site.each_context(request).get("site_title") or ""
        message = EmailMessage(
            subject=_("Test mail from %(site)s") % {"site": site} if site else _("Test mail"),
            body=_("This test mail went out through the mail settings. Nothing else to do."),
            to=[to],
            connection=get_connection(),
        )
        try:
            message.send()
        except Exception as exc:  # noqa: BLE001 - every relay problem is said on the page and in the audit trail
            record(MAIL_TEST_ACTION, request=request, result=Result.FAILED, details={"error": type(exc).__name__})
            messages.error(
                request,
                _("The test mail was not sent: %(error)s") % {"error": str(exc) or type(exc).__name__},
            )
        else:
            record(MAIL_TEST_ACTION, request=request, details={"to": to})
            messages.success(request, _("A test mail went out to %(to)s.") % {"to": to})
        return HttpResponseRedirect(page_link(group.key()))

    return admin_site.admin_view(view)
