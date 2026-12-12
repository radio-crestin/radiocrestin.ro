"""The Settings pages (DESIGN_SYSTEM.md §15).

    settings/               SettingsIndexPage (admin:settings): cards under "Personal settings" and each group's
                            heading, a search across them; ?open=<key> (an older link) goes to that group's page
    settings/personal/...   personal_pages.py: Personal details, Appearance and Notifications, a page each
    settings/<key>/         SettingsGroupPage (admin:settings_group, also admin:settings_save): one group, a form per
                            section (one fieldset), each saved alone and handed to the change handler (changes.py)
    settings/mail/test/     POST: a test mail to the signed-in user

A group is seen by whoever ``may_view`` it and saved, and Mail's test mail sent, by whoever ``may_change`` it: its view
and change permissions, and Mail also asks for a superuser (models/); every saved change is audited by the change
handler.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING, Any, ClassVar
from urllib.parse import urlencode

from django.contrib import messages
from django.core.exceptions import BadRequest, PermissionDenied
from django.core.mail import EmailMessage, get_connection
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect
from django.urls import reverse
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from django.views.decorators.http import require_POST

from ..ui.pages import Crumb
from ..ui.views import UIPage
from . import changes
from .forms import CLEAR_PREFIX, build_form
from .registry import group_by_key, visible_groups
from .versions import version_of

if TYPE_CHECKING:
    from django import forms

    from .models import SettingsGroup

MAIL_TEST_ACTION = "settings.mail_test"
SECTION_FIELD = "_section"  # which section a POST saves (its number, from 1)
SECTION_TEMPLATE = "admin_portal/settings_groups/_group_section.html"


def group_link(key: str) -> str:
    return reverse("admin:settings_group", args=[key])


def page_link(*open_keys: str, query: str = "") -> str:
    """The first group's page; without one, the Settings index (searched for ``query``). Kept for older callers."""
    if open_keys:
        return group_link(open_keys[0])
    found = reverse("admin:settings")
    return f"{found}?{urlencode({'q': query})}" if query else found


def haystack(group: type[SettingsGroup]) -> str:
    """What the search looks through: the group's label, description, heading and its fields' labels and help."""
    texts = [group.label(), str(group.settings_description), str(group.settings_section)]
    for heading, description, names in group.fieldsets():
        texts += [heading, description]
        for name in names:
            field = group._meta.get_field(name)
            texts += [str(field.verbose_name), str(field.help_text)]
    return " ".join(texts).casefold()


@dataclass(frozen=True)
class SettingsLink:
    """A Settings page someone may open: its card on the index, its "Go to" result in the search palette."""

    key: str
    icon: str
    label: str
    description: str
    href: str
    section: str
    search: str  # the words a search looks through, in lower case


def personal_links() -> list[SettingsLink]:
    """Everyone's own pages, under "Personal settings"."""
    section = _("Personal settings")
    pages = [
        ("profile", "user", _("Personal details"), _("Your name, your language and how you sign in"),
         _("profile name email account sign-in password language passkeys two-step authentication sessions")),
        ("appearance", "sun", _("Appearance"), _("Mode, density, motion and page width"),
         _("light dark system theme compact comfortable reduced width")),
        ("notifications", "bell", _("Notifications"), _("What you hear about, in the app and by email"),
         _("in the app email action required updates")),
    ]  # fmt: skip
    return [
        SettingsLink(
            key=f"personal-{key}",
            icon=icon,
            label=label,
            description=description,
            href=reverse(f"admin:settings_{key}"),
            section=section,
            search=f"{label} {description} {words} {section}".casefold(),
        )
        for key, icon, label, description, words in pages
    ]


def _group_settings_link(group: type[SettingsGroup]) -> SettingsLink:
    return SettingsLink(
        key=group.key(),
        icon=group.settings_icon,
        label=group.label(),
        description=str(group.settings_description),
        href=group_link(group.key()),
        section=str(group.settings_section),
        search=haystack(group),
    )


def group_links(user: Any) -> list[SettingsLink]:
    """The groups ``user`` may see, in the index's order."""
    return [_group_settings_link(group) for group in visible_groups(user)]


def settings_links(user: Any) -> list[SettingsLink]:
    """Every Settings page ``user`` may open: their own first, then the groups they may see (search.py's "Go to")."""
    return personal_links() + group_links(user)


def _group_states(request: HttpRequest, group: type[SettingsGroup]) -> list[str]:
    """The words next to a group's title: its own state, a change waiting, "Read only"."""
    states = [state for state in (group.load().state(), changes.handler().state(request, group)) if state]
    if not group.may_change(request.user):
        states.append(_("Read only"))
    return states


class SettingsIndexPage(UIPage):
    """Every setting a person may open, as cards: their own first ("Personal settings"), then each group under its
    heading."""

    title = gettext_lazy("Settings")
    permission = None  # everyone the admin lets in has personal settings
    template_name = "admin_portal/settings_groups/index.html"

    def get(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        opened = [key for key in request.GET.get("open", "").split(",") if key]
        if opened:  # a link from before groups had pages of their own
            return HttpResponseRedirect(group_link(opened[0]))
        return super().get(request, *args, **kwargs)

    def cards(self) -> list[dict[str, Any]]:
        cards = [{**asdict(link), "states": []} for link in personal_links()]
        for group in visible_groups(self.request.user):
            cards.append({**asdict(_group_settings_link(group)), "states": _group_states(self.request, group)})
        return cards

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        query = self.request.GET.get("q", "").strip()
        words = query.casefold().split()
        sections: list[dict[str, Any]] = []
        for card in self.cards():
            if not sections or sections[-1]["title"] != card["section"]:
                sections.append({"title": card["section"], "cards": []})
            if all(word in card["search"] for word in words):
                sections[-1]["cards"].append(card)
        context.update(query=query, sections=[section for section in sections if section["cards"]])
        return context


def _group_or_404(request: HttpRequest, key: str) -> type[SettingsGroup]:
    group = group_by_key(key)
    if group is None or not group.is_shown() or not group.may_view(request.user):
        raise Http404
    return group


@dataclass
class Section:
    """One section of a group's page: a fieldset, with a form of its own fields, saved alone."""

    number: int
    heading: str
    description: str
    names: list[str]
    form: forms.ModelForm
    # The form just posted, whose errors this section says ("Couldn't save"; it starts as changed).
    shows_errors: bool = False
    # Its heading and description are shown (not for the one section of a group without fieldsets: the page's title
    # and line say them already).
    titled: bool = True

    @property
    def id(self) -> str:
        return f"section-{self.number}"

    @property
    def failed(self) -> bool:
        return self.shows_errors and bool(self.form.errors)

    def rows(self) -> list[dict[str, Any]]:
        """The section's fields, each secret one with its "Remove" box."""
        rows = []
        for name in self.names:
            if name not in self.form.fields:
                continue
            clear_name = f"{CLEAR_PREFIX}{name}"
            clear = self.form[clear_name] if clear_name in self.form.fields else None
            rows.append({"field": self.form[name], "clear": clear})
        return rows


class SettingsGroupPage(UIPage):
    """One settings group: its sections (heading and description on top, label-left rows), each with its own Cancel
    and Save. Seen by whoever ``may_view`` the group (else 404), saved by whoever ``may_change`` it (else 403).

    A POST names its section (``_section``, its number) and saves only that section's fields; one without (an older
    form posting the whole page) saves every field. An htmx request whose target is a section (``section-<n>``) gets
    only that section, with the toasts out of band: a section's Save swaps only its section, so the others keep what
    was typed in them."""

    template_name = "admin_portal/settings_groups/group.html"
    boost_safe: ClassVar[bool] = False  # unfold's widgets start with the page

    group: type[SettingsGroup]

    def dispatch(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        if request.user.is_authenticated:
            self.group = _group_or_404(request, kwargs["key"])
        return super().dispatch(request, *args, **kwargs)

    def get_title(self) -> str:
        return self.group.label()

    def get_summary(self) -> str:
        return str(self.group.settings_description)

    def get_breadcrumbs(self) -> list[Crumb]:
        return [Crumb(gettext_lazy("Settings"), reverse("admin:settings"))]

    def get_badges(self) -> list[tuple[str, Any]]:
        return [("neutral", state) for state in _group_states(self.request, self.group)]

    def get_template_names(self) -> list[str]:
        return [SECTION_TEMPLATE] if self.asked_section() else [self.template_name]

    def asked_section(self) -> int | None:
        """The section an htmx request asks for alone (its target is the section's id), or None."""
        htmx = self.request.htmx
        if not (htmx.partial and htmx.target):
            return None
        for number in range(1, len(self.group.fieldsets()) + 1):
            if htmx.target == f"section-{number}":
                return number
        return None

    def sections(self, posted: int | None = None, bound: forms.ModelForm | None = None) -> list[Section]:
        """The page's sections, each with a form of its own fields; ``bound`` (the form just posted for section
        ``posted``, or for every field when ``posted`` is None) stands in for the forms it covers."""
        group = self.group
        found = []
        for number, (heading, description, names) in enumerate(group.fieldsets(), start=1):
            covered = bound is not None and posted in (None, number)
            form = bound if covered else build_form(group, self.request, group.load(), fields=names)
            # A whole-page form's errors not of one field show in the first section.
            shows_errors = covered and (posted == number or number == 1)
            found.append(
                Section(number, heading, description, names, form, shows_errors, titled=bool(group.settings_fieldsets))
            )
        return found

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        from .models import MailSettings  # noqa: PLC0415

        bound = kwargs.pop("bound", (None, None))
        context = super().get_context_data(**kwargs)
        group = self.group
        sections = self.sections(*bound)
        asked = self.asked_section()
        may_change = group.may_change(self.request.user)
        context.update(
            group=group,
            sections=sections,
            section=sections[asked - 1] if asked else None,
            section_only=bool(asked),
            may_change=may_change,
            locked="" if may_change else _("Ask an administrator to change this."),
            # Only once someone saved it: the row made after migrate has a time too, but nobody chose those values.
            changed_at=group.load().changed_at if version_of(group._meta.label) else None,
            mail_test=group is MailSettings and may_change,
        )
        return context

    def posted_section(self) -> int | None:
        """The section a POST saves (``_section``), None for the whole page; another value is a bad request."""
        raw = self.request.POST.get(SECTION_FIELD)
        if raw is None:
            return None
        if not raw.isdigit() or not 1 <= int(raw) <= len(self.group.fieldsets()):
            msg = f"No section {raw!r} in {self.group.key()}."
            raise BadRequest(msg)
        return int(raw)

    def post(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        group = self.group
        if not group.may_change(request.user):
            raise PermissionDenied
        posted = self.posted_section()
        fields = group.page_fields() if posted is None else group.fieldsets()[posted - 1][2]
        before = group.load()
        form = build_form(group, request, group.load(), data=request.POST, fields=fields)
        if not form.is_valid():
            context = self.get_context_data(bound=(posted, form), **kwargs)
            return self.render_to_response(context, status=400)
        after = form.save(commit=False)
        changed = [name for name in group.value_fields() if getattr(before, name) != getattr(after, name)]
        if not changed:
            messages.info(request, _("Nothing changed in %(group)s.") % {"group": group.label()})
            return HttpResponseRedirect(group_link(group.key()))
        change = changes.SettingsChange(group=group, before=before, after=after, changed=changed, request=request)
        outcome = changes.handler().submit(change)
        if outcome.message:
            (messages.success if outcome.applied else messages.info)(request, outcome.message)
        return HttpResponseRedirect(group_link(group.key()))


def mail_test_view(admin_site: Any) -> Any:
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
            return HttpResponseRedirect(group_link(group.key()))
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
        return HttpResponseRedirect(group_link(group.key()))

    return admin_site.admin_view(view)
