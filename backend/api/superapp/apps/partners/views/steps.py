"""The first steps after the password, as admin pages: (b) the terms, (c) who owns it and who represents it
(services/onboarding.py decides the step; the guard sends a partner on a step to its page)."""
from django.shortcuts import redirect
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.ui.views import UIFormPage

from ..forms import OwnershipForm, TermsForm
from ..partner_admin import partner_view
from ..services import answers, evidence, onboarding, terms
from .pages import PartnerPageMixin, step_url

STEPS = (('password', _('Password')), (onboarding.TERMS, _('Terms')), (onboarding.OWNERSHIP, _('Owner')))


def steps_context(current: str) -> list[dict]:
    names = [name for name, _label in STEPS]
    return [{'label': label, 'done': names.index(name) < names.index(current), 'current': name == current,
             'number': index + 1} for index, (name, label) in enumerate(STEPS)]


@partner_view
class TermsStepPage(PartnerPageMixin, UIFormPage):
    step = onboarding.TERMS
    title = _('Accept the terms')
    summary = _("So that Radio Creștin keeps playing your content on the website and in the apps, we need the "
                "owner's agreement.")
    template_name = 'partners/admin/start_terms.html'
    form_class = TermsForm

    def version(self):
        return terms.current(self.agreement.kind)

    def get_form_kwargs(self):
        version = self.version()
        return {**super().get_form_kwargs(),
                'consents': terms.consents_for(self.agreement, version) if version else []}

    def get_context_data(self, **kwargs):
        return {**super().get_context_data(**kwargs), 'version': self.version(),
                'steps': steps_context(onboarding.TERMS)}

    def form_valid(self, form):
        version = self.version()
        if version is None:
            return self.form_invalid(form)
        terms.accept(self.agreement, version, evidence.from_request(self.request), form.ticked())
        return redirect(step_url(self.account))


class OwnershipFormMixin:
    """The owner's form: the agreement's legal details, the account's address for an individual."""

    form_class = OwnershipForm

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), 'account_email': self.request.user.email}

    def get_initial(self):
        values = answers.legal_values(self.agreement)
        values['country'] = values.get('country') or 'România'
        return values

    def form_valid(self, form):
        answers.save_ownership(self.agreement, form.cleaned_data, evidence.from_request(self.request))
        return super().form_valid(form)


@partner_view
class OwnershipStepPage(PartnerPageMixin, OwnershipFormMixin, UIFormPage):
    """Step (c); afterwards the same form is the account's "Owner" (views/account.py)."""

    step = onboarding.OWNERSHIP
    title = _('Who owns it')
    summary = _('The owner who agrees, and who represents it. These details are not published.')
    template_name = 'partners/admin/start_owner.html'

    def get_context_data(self, **kwargs):
        return {**super().get_context_data(**kwargs), 'steps': steps_context(onboarding.OWNERSHIP),
                'submit': _('Continue')}

    def get_success_url(self):
        return step_url(self.account)
