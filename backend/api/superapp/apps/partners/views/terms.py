"""The partner's "Terms" page: what stands, a new version waiting for its decision (accept it here), the decisions so
far, and the way to reject (a confirmation naming what happens, then services/rejection.py)."""
import logging

from django.contrib import messages
from django.contrib.auth import logout
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.ui.pages import Action
from superapp.apps.admin_portal.ui.views import UIFormPage, UIPage
from superapp.apps.radio_crestin.models import AgreementKind
from superapp.apps.radio_crestin.services import agreements as rc

from ..forms import TermsForm
from ..partner_admin import partner_view
from ..services import evidence, rejection, terms
from ..tasks.terms import send_rejection_emails
from .pages import PartnerPageMixin

logger = logging.getLogger(__name__)


@partner_view
class TermsPage(PartnerPageMixin, UIFormPage):
    title = _('Terms')
    summary = _('The terms you agreed to, and new versions waiting for your decision.')
    template_name = 'partners/admin/terms.html'
    form_class = TermsForm

    def get_actions(self):
        return [Action(_('Reject the terms'), href=reverse('admin:partners_terms_reject'), css='el-btn-dangerous')]

    def get_form_kwargs(self):
        self.pending = terms.pending(self.agreement)
        consents = terms.consents_for(self.agreement, self.pending) if self.pending is not None else []
        return {**super().get_form_kwargs(), 'consents': consents}

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            pending=self.pending, accepted=terms.accepted_decision(self.agreement),
            decisions=list(terms.decisions(self.agreement)[:10]), terms_banner=None,
        )
        return context

    def form_valid(self, form):
        if self.pending is None:
            return redirect('admin:partners_terms')
        terms.accept(self.agreement, self.pending, evidence.from_request(self.request), form.ticked())
        messages.success(self.request, gettext('You accepted %(title)s.') % {'title': self.pending.title})
        return redirect('admin:partners_terms')


@partner_view
class RejectPage(PartnerPageMixin, UIPage):
    """A confirmation that names what happens; posting it rejects, signs the partner out and says what was done."""

    title = _('Reject the terms?')
    template_name = 'partners/admin/reject.html'

    def get_breadcrumbs(self):
        from superapp.apps.admin_portal.ui.pages import Crumb

        return [Crumb(_('Terms'), reverse('admin:partners_terms'))]

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(version=terms.pending(self.agreement) or terms.current(self.agreement.kind),
                       stations=rc.stations_of(self.agreement), terms_banner=None)
        return context

    def post(self, request, *args, **kwargs):
        agreement = self.agreement
        done = rejection.reject(self.account, evidence.from_request(request))
        rejection.tell_staff(done)
        try:
            send_rejection_emails.delay(done.decision.pk, done.email, done.station_titles)
        except Exception:  # the rejection stands; the emails are a convenience
            logger.exception('Could not queue the rejection emails of agreement %s', agreement.pk)
        logout(request)
        # Signed out: the confirmation is a page of its own, outside the admin (in Romanian, as the access page).
        return render(request, 'partners/rejected.html', {
            'station_titles': done.station_titles, 'email': done.email,
            'is_station': agreement.kind == AgreementKind.STATION,
        })
