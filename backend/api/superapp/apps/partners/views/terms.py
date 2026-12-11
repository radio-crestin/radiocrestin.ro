"""The partner's "Terms" page: what stands, a new version waiting for its decision (accept it here) and the decisions so
far. There is no rejecting: a partner who doesn't agree deletes its account (views/account.py), before the new
version applies."""
from django.contrib import messages
from django.shortcuts import redirect
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.ui.views import UIFormPage

from ..forms import TermsForm
from ..partner_admin import partner_view
from ..services import evidence, terms
from .pages import PartnerPageMixin


@partner_view
class TermsPage(PartnerPageMixin, UIFormPage):
    title = _('Terms')
    summary = _('The terms you agreed to, and new versions waiting for your decision.')
    template_name = 'partners/admin/terms.html'
    form_class = TermsForm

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
