"""The partner's "My account": its sign-in (the password through the account pages), the owner and representative,
the public contacts, the terms, the emails it gets, and the way out: "Delete account" (services/leaving.py)."""
import logging

from allauth.account.forms import ChangePasswordForm
from django import forms
from django.contrib import messages
from django.contrib.auth import logout
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _
from django.views import View

from superapp.apps.admin_portal.ui import containers, record_views
from superapp.apps.admin_portal.ui.htmx import is_htmx
from superapp.apps.admin_portal.ui.pages import Action, Crumb
from superapp.apps.admin_portal.ui.views import UIFormPage, UIPage
from superapp.apps.radio_crestin.models import AgreementKind
from superapp.apps.radio_crestin.services import agreements as rc

from ..forms import ContactsForm, OwnershipForm, form_skeleton
from ..partner_admin import partner_view
from ..services import answers, evidence, leaving, reviews, terms
from ..tasks.terms import send_leaving_emails
from .pages import PartnerPageMixin, SectionDialogMixin

logger = logging.getLogger(__name__)
LEFT_KEY = 'partners_account_deleted'  # what the confirmation shows, in the new session after signing out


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
class AccountPage(PartnerPageMixin, UIPage):
    """Its sections, each changed in a dialog over it (SectionDialogMixin): the page carries their forms' scripts
    (the owner's type cards, the WhatsApp field), as scripts in a dialog never run."""

    title = _('My account')
    template_name = 'partners/admin/account.html'

    def get_actions(self):
        password = form_skeleton(ChangePasswordForm(user=self.request.user))  # its skeleton while it loads
        return [Action(_('Change password'), href=reverse('account_change_password'), icon='key',
                       attrs={'data-ui-dialog': '', 'data-ui-rows': password, 'data-no-prefetch': ''})]

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            contacts=answers.owner_contacts(self.agreement) if self.is_station else None,
            legal=answers.legal_values(self.agreement),
            accepted=terms.accepted_decision(self.agreement),
            decisions=list(terms.decisions(self.agreement)[:3]),
            review_emails=self.account.review_emails if self.is_station else None,
            dialog_media=OwnershipForm().media + ContactsForm().media,
            # Each dialog's skeleton while it loads (admin_portal containers.js).
            dialog_rows={'owner': form_skeleton(OwnershipForm()), 'contacts': form_skeleton(ContactsForm()),
                         'emails': form_skeleton(EmailPreferencesForm(account=self.account))},
        )
        return context


@partner_view
class EmailsPage(SectionDialogMixin, PartnerPageMixin, UIFormPage):
    """The emails it gets: a station owner's switch for the email about each new written review."""

    title = _('Emails')
    template_name = 'partners/admin/form.html'
    form_class = EmailPreferencesForm
    section = 'account-emails'
    kind = AgreementKind.STATION

    def get_initial(self):
        return self.form_class.initial_for(self.account)

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), 'account': self.account}

    def get_breadcrumbs(self):
        return [Crumb(_('My account'), reverse('admin:partners_account'))]

    def get_context_data(self, **kwargs):
        return {**super().get_context_data(**kwargs), 'cancel': reverse('admin:partners_account')}

    def form_valid(self, form):
        form.save_for(self.account)
        return self.saved_section(gettext('Saved.'))


@partner_view
class OwnerPage(SectionDialogMixin, PartnerPageMixin, UIFormPage):
    """The owner and its representative, changed after the first steps (recorded as an accepting answer; they go
    into the owner at once)."""

    title = _('Owner')
    summary = _("Details of the owner and their representative. We don’t publish this information.")
    template_name = 'partners/admin/owner.html'
    form_class = OwnershipForm
    section = 'account-owner'
    dialog_size = 'md'
    dialog_fields = 'partners/admin/owner_fields.html'

    def get_initial(self):
        values = answers.legal_values(self.agreement)
        values['country'] = values.get('country') or 'România'
        return values

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), 'kind': self.agreement.kind}  # a station's rights or a producer's

    def form_valid(self, form):
        answers.save_ownership(self.agreement, form.cleaned_data, evidence.from_request(self.request))
        return self.saved_section(_("The owner's details are saved."))

    def get_breadcrumbs(self):
        return [Crumb(_('My account'), reverse('admin:partners_account'))]

    def get_context_data(self, **kwargs):
        return {**super().get_context_data(**kwargs), 'submit': _('Save'),
                'cancel': reverse('admin:partners_account')}


class DeleteAccountForm(forms.Form):
    understood = forms.BooleanField(label=_("I understand that this can't be undone"))


@partner_view
class DeleteAccountPage(PartnerPageMixin, UIPage):
    """"Delete account": a dialog naming what happens (a page without JavaScript); confirmed, the account goes
    (services/leaving.py), the partner is signed out and sees what was done (AccountDeletedPage)."""

    title = _('Delete your account?')

    def get(self, request, *args, **kwargs):
        return self.dialog(DeleteAccountForm())

    def post(self, request, *args, **kwargs):
        form = DeleteAccountForm(request.POST)
        if not form.is_valid():
            return self.dialog(form)
        agreement = self.agreement
        left = leaving.delete_account(self.account, evidence.from_request(request))
        leaving.tell_staff(left)
        try:
            send_leaving_emails.delay(left.decision.pk, left.email, left.station_titles)
        except Exception:  # the deletion stands; the emails are a convenience
            logger.exception('Could not queue the emails of agreement %s deleting its account', agreement.pk)
        logout(request)
        request.session[LEFT_KEY] = {'station_titles': left.station_titles, 'email': left.email,
                                     'is_station': agreement.kind == AgreementKind.STATION}
        done = reverse('admin:partners_account_deleted')
        return containers.go(done) if containers.container_of(request) or is_htmx(request) else redirect(done)

    def dialog(self, form):
        return record_views.dialog_response(self.request, {
            **self.get_context_data(),
            'title': self.title, 'form': form, 'url': self.request.get_full_path(), 'size': '',
            'template': 'partners/admin/delete_account.html', 'stations': rc.stations_of(self.agreement),
            'submit': gettext('Delete account'), 'danger': True, 'cautious': True,
            'cancel': reverse('admin:partners_account'),
        })


class AccountDeletedPage(View):
    """Signed out: what was done, once (an account page, as the sign-in). Anyone else goes to the sign-in."""

    def get(self, request):
        left = request.session.pop(LEFT_KEY, None)
        if left is None:
            return redirect('account_login')
        return render(request, 'partners/access/account_deleted.html', left)
