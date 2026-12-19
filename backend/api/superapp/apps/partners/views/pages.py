"""What every partner page of the admin has (terms.py, account.py, details.py; the first steps are
views/onboarding.py): the partner's account and agreement, its onboarding step, and the terms banner while a new
version waits for its decision.

Each page is a theme page (UIPage, UIFormPage) marked with `partner_view` and added to the admin's URLs in urls.py.
"""
from django.http import Http404
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.translation import gettext_lazy as _

from superapp.apps.radio_crestin.models import AgreementKind

from .. import access
from ..services import onboarding, terms

STEP_PAGES = {onboarding.OWNER: 'admin:partners_start_owner',
              onboarding.REPRESENTATIVE: 'admin:partners_start_representative',
              onboarding.TERMS: 'admin:partners_start_terms'}
SAVED = _("We’ve received your changes. We’ll review them before publishing them on the website and in the apps.")


def current_step(account) -> str | None:
    """The onboarding step to do now; None once done (kept done: `onboarded_at`)."""
    if account is None or account.onboarded_at is not None:
        return None
    return onboarding.step(account)


def step_url(account) -> str:
    step = current_step(account)
    return reverse(STEP_PAGES[step]) if step else reverse('admin:index')


def terms_banner(request) -> dict | None:
    """The new version waiting for the partner's decision, for a page's banner (partners/admin/terms_banner.html)."""
    account = access.account_for(request)
    if account is None or current_step(account) is not None:
        return None
    version = terms.pending(account.agreement)
    return {'version': version} if version is not None else None


class PartnerPageMixin:
    """`account`, `agreement`, the kind (`is_station`), and the page's step (`step`: the onboarding step this page
    is; None, a page for after the steps)."""

    step: str | None = None
    kind: str | None = None  # AgreementKind: only partners of this kind (else 404)
    boost_safe = False  # forms whose scripts must run on load

    def setup(self, request, *args, **kwargs):
        super().setup(request, *args, **kwargs)
        self.account = access.account_for(request)
        self.agreement = self.account.agreement if self.account is not None else None

    def dispatch(self, request, *args, **kwargs):
        if self.account is not None:
            if self.kind is not None and self.agreement.kind != self.kind:
                raise Http404
            if current_step(self.account) != self.step:
                return redirect(step_url(self.account))
        return super().dispatch(request, *args, **kwargs)

    @property
    def is_station(self) -> bool:
        return self.agreement is not None and self.agreement.kind == AgreementKind.STATION

    def form_invalid(self, form):
        """The form again with its problems, as the admin's forms answer (422)."""
        response = super().form_invalid(form)
        response.status_code = 422
        return response

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(agreement=self.agreement, account=self.account, is_station=self.is_station,
                       terms_banner=None if self.step else terms_banner(self.request))
        return context


class SectionDialogMixin:
    """A section of My account changed in admin_portal's centered dialog (the user, 2026-12-11: "editing a page
    section to open it in a modal"; My account's "Change" links carry data-ui-dialog). Inside the dialog the form is
    its body (section_dialog.html in ui/containers/frame.html) and its problems stay there (422); a save closes it
    and loads only that section of My account again (`section`: the id of its partial in account.html), the toast
    with it. Opened directly (a new tab, no JavaScript) it is a page, as before, and goes back to My account."""

    section = ''
    dialog_size = ''  # "" (496 px) or "md" (648 px), admin_portal's dialog sizes
    dialog_fields = ''  # the fields' own template; default every field

    def in_dialog(self) -> bool:
        from superapp.apps.admin_portal.ui import containers

        return bool(containers.container_of(self.request))

    def get_template_names(self):
        return ['partners/admin/section_dialog.html'] if self.in_dialog() else super().get_template_names()

    def get_context_data(self, **kwargs):
        return {**super().get_context_data(**kwargs), 'dialog_size': self.dialog_size,
                'dialog_fields': self.dialog_fields, 'in_dialog': self.in_dialog(), 'summary': self.get_summary()}

    def form_invalid(self, form):
        from superapp.apps.admin_portal.ui import containers

        response = super().form_invalid(form)
        return containers.invalid(response) if self.in_dialog() else response

    def saved_section(self, message):
        from django.contrib import messages

        from superapp.apps.admin_portal.ui import containers

        messages.success(self.request, str(message))
        return containers.saved(self.section) if self.in_dialog() else redirect('admin:partners_account')
