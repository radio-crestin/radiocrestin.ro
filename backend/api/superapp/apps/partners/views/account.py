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
from superapp.apps.radio_crestin.models import AgreementKind

from ..forms import OwnershipForm
from ..partner_admin import partner_view
from ..services import answers, evidence, reviews, terms
from .pages import PartnerPageMixin


class EmailPreferencesForm(forms.Form):
    """The emails a partner may turn off, one switch each, kept on its PartnerAccount. A station owner's only: the
    email about each new written review on its stations (services/reviews.py)."""

    review_emails = forms.BooleanField(
        label=_('An email for each new review with a message'), required=False,
        help_text=_('At most 20 a day, to your sign-in address. You see every review under Reviews.'))

    def __init__(self, *args, account=None, **kwargs):
        super().__init__(*args, **kwargs)
        if account is None or account.agreement.kind != AgreementKind.STATION:
            del self.fields['review_emails']

    @classmethod
    def initial_for(cls, account) -> dict:
        return {'review_emails': account.review_emails}

    def save_for(self, account) -> None:
        if 'review_emails' in self.fields:
            reviews.set_review_emails(account, self.cleaned_data['review_emails'])


@partner_view
class AccountPage(PartnerPageMixin, UIFormPage):
    title = _('My account')
    template_name = 'partners/admin/account.html'
    form_class = EmailPreferencesForm

    def get_actions(self):
        return [Action(_('Change password'), href=reverse('account_change_password'), icon='key')]

    def get_initial(self):
        return self.form_class.initial_for(self.account)

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), 'account': self.account}

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            contacts=answers.owner_contacts(self.agreement) if self.is_station else None,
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
class OwnerPage(PartnerPageMixin, UIFormPage):
    """The owner and its representative, changed after the first steps (recorded as an accepting answer; they go
    into the owner at once)."""

    title = _('Owner')
    summary = _('The owner who agrees, and who represents it. These details are not published.')
    template_name = 'partners/admin/owner.html'
    form_class = OwnershipForm

    def get_initial(self):
        values = answers.legal_values(self.agreement)
        values['country'] = values.get('country') or 'România'
        return values

    def form_valid(self, form):
        answers.save_ownership(self.agreement, form.cleaned_data, evidence.from_request(self.request))
        return super().form_valid(form)

    def get_breadcrumbs(self):
        return [Crumb(_('My account'), reverse('admin:partners_account'))]

    def get_context_data(self, **kwargs):
        return {**super().get_context_data(**kwargs), 'submit': _('Save')}

    def get_success_message(self, form):
        return _("The owner's details are saved.")

    def get_success_url(self):
        return reverse('admin:partners_account')
