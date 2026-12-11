"""What every page of the portal does first: a signed-in partner only (staff go to the admin), on the step of its
onboarding it has reached, with the terms banner while a new version waits for its decision."""
from django.contrib.auth.views import redirect_to_login
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views import View

from superapp.apps.radio_crestin.models import AgreementKind

from ..services import accounts, onboarding, terms

STEP_URLS = {onboarding.TERMS: 'partners:onboarding_terms', onboarding.OWNERSHIP: 'partners:onboarding_ownership'}
NO_CACHE = 'private, no-store'


def no_store(response):
    """The portal's pages hold a partner's details: never cached, never indexed."""
    response['Cache-Control'] = NO_CACHE
    response['X-Robots-Tag'] = 'noindex, nofollow'
    return response


class PartnerView(View):
    """The base of the signed-in pages. `step`: the onboarding step this page is (None: a page for after it)."""

    step: str | None = None

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path(), reverse('partners:login'))
        self.account = accounts.account_of(request.user)
        if self.account is None:
            if request.user.is_staff:
                return redirect('admin:index')
            return no_store(render(request, 'partners/no_access.html', status=403))
        self.agreement = self.account.agreement
        current_step = onboarding.step(self.account)
        if current_step != self.step:
            # Steps go in order; a page after them waits until they are done, a done step moves on.
            return redirect(STEP_URLS[current_step] if current_step else 'partners:home')
        return no_store(super().dispatch(request, *args, **kwargs))

    def render(self, template: str, context: dict | None = None, status: int = 200):
        return render(self.request, template, {**self.base_context(), **(context or {})}, status=status)

    def base_context(self) -> dict:
        agreement = self.agreement
        return {
            'account': self.account,
            'agreement': agreement,
            'partner_name': agreement.owner.name if agreement.owner_id else agreement.title,
            'is_station': agreement.kind == AgreementKind.STATION,
            'onboarding': self.step is not None,
            'pending_terms': None if self.step else terms.pending(agreement),
        }
