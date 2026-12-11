"""The partner's "My account": its sign-in (the password through the account pages), the owner and representative,
the terms, the emails it gets, and the way out (rejecting the terms)."""
from django import forms
from django.contrib import messages
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.ui.pages import Action, Crumb
from superapp.apps.admin_portal.ui.views import UIFormPage

from ..partner_admin import partner_view
from ..services import answers, terms
from .pages import PartnerPageMixin
from .steps import OwnershipFormMixin


class EmailPreferencesForm(forms.Form):
    """The emails a partner may turn off, one switch each (`initial_for` / `save_for` read and keep them). Without
    fields the card isn't shown."""

    @classmethod
    def initial_for(cls, account) -> dict:
        return {}

    def save_for(self, account) -> None:
        pass


@partner_view
class AccountPage(PartnerPageMixin, UIFormPage):
    title = _('My account')
    template_name = 'partners/admin/account.html'
    form_class = EmailPreferencesForm

    def get_actions(self):
        return [Action(_('Change password'), href=reverse('account_change_password'), icon='key')]

    def get_initial(self):
        return self.form_class.initial_for(self.account)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            legal=answers.legal_values(self.agreement),
            accepted=terms.accepted_decision(self.agreement),
            decisions=list(terms.decisions(self.agreement)[:3]),
        )
        return context

    def form_valid(self, form):
        form.save_for(self.account)
        messages.success(self.request, gettext('Saved.'))
        return redirect('admin:partners_account')


@partner_view
class OwnerPage(PartnerPageMixin, OwnershipFormMixin, UIFormPage):
    """The owner and its representative, changed after the first steps (they go into the owner at once)."""

    title = _('Owner')
    summary = _('The owner who agrees, and who represents it. These details are not published.')
    template_name = 'partners/admin/owner.html'

    def get_breadcrumbs(self):
        return [Crumb(_('My account'), reverse('admin:partners_account'))]

    def get_context_data(self, **kwargs):
        return {**super().get_context_data(**kwargs), 'submit': _('Save')}

    def get_success_message(self, form):
        return _("The owner's details are saved.")

    def get_success_url(self):
        return reverse('admin:partners_account')
