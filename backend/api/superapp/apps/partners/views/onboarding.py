"""The first steps after the password: pages in the sign-in card (the admin's account pages: no sidebar, no top bar;
templates/partners/onboarding/), one section each, under a stepper.

The order is services/onboarding.py's; the guard sends a partner on its first steps to the step it is on. A step
done before the terms can be opened again (the stepper links it) and changed. After the terms a station owner goes
to My stations, where each station waits for its review (services/station_reviews.py); a producer goes Home."""
from django.contrib import messages
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy
from django.views.generic import FormView

from superapp.apps.radio_crestin.models import AgreementKind
from superapp.apps.radio_crestin.services import agreements as rc

from .. import access
from ..forms import OwnerStepForm, RepresentativeForm, TermsForm, large_inputs
from ..services import evidence, onboarding, terms
from .pages import STEP_PAGES, current_step, step_url
from .station_review import review_page_url

# The steps' names in the stepper (their own context: "Owner" here is the partner's word, "Titular").
LABELS = {
    onboarding.PASSWORD: pgettext_lazy('partner first steps', 'Password'),
    onboarding.OWNER: pgettext_lazy('partner first steps', 'Owner'),
    onboarding.REPRESENTATIVE: pgettext_lazy('partner first steps', 'Representative'),
    onboarding.TERMS: pgettext_lazy('partner first steps', 'Terms'),
}
FIRST_STEPS = (onboarding.OWNER, onboarding.REPRESENTATIVE, onboarding.TERMS)


def stepper(kind: str, current: str, given: dict | None = None, *, open_steps=()) -> list[dict]:
    """The steps a partner of this kind goes through (the owner's page names the representative too), each done,
    current or to come; `open_steps` are links (done steps that can be changed)."""
    names = [onboarding.PASSWORD, onboarding.OWNER]
    if current == onboarding.REPRESENTATIVE:  # the owner's page names the representative; this page is a fallback
        names.append(onboarding.REPRESENTATIVE)
    names.append(onboarding.TERMS)
    position = names.index(current) if current in names else len(names)
    return [{'label': LABELS[name], 'number': index + 1, 'done': index < position, 'current': name == current,
             'url': reverse(STEP_PAGES[name]) if name in open_steps and name != current else ''}
            for index, name in enumerate(names)]


class CardPage:
    """A page in the sign-in card for the signed-in partner (`account`, `agreement`); its form at the card's size,
    answering 422 when it has problems."""

    template_name = 'partners/onboarding/step.html'
    title = ''
    summary = ''

    def setup(self, request, *args, **kwargs):
        super().setup(request, *args, **kwargs)
        self.account = access.account_for(request)
        self.agreement = self.account.agreement

    def get_form(self, form_class=None):
        return large_inputs(super().get_form(form_class))

    def form_invalid(self, form):
        response = super().form_invalid(form)
        response.status_code = 422
        return response

    def get_context_data(self, **kwargs):
        return {**super().get_context_data(**kwargs), 'title': self.title, 'summary': self.summary,
                'agreement': self.agreement, 'is_station': self.agreement.kind == AgreementKind.STATION}


class StepPage(CardPage, FormView):
    """One of the first steps: opened while it is the step to do, or a step before it (to change it)."""

    step = ''

    def dispatch(self, request, *args, **kwargs):
        now = current_step(self.account)
        if now is None or FIRST_STEPS.index(self.step) > FIRST_STEPS.index(now) or not self.applies():
            return redirect(step_url(self.account))
        return super().dispatch(request, *args, **kwargs)

    def applies(self) -> bool:
        return True

    def given(self) -> dict:
        return onboarding.values(self.account)

    def get_context_data(self, **kwargs):
        now = current_step(self.account)
        open_steps = FIRST_STEPS[:FIRST_STEPS.index(now) + 1]
        return {**super().get_context_data(**kwargs),
                'steps': stepper(self.agreement.kind, self.step, self.given(), open_steps=open_steps)}

    def get_success_url(self):
        return step_url(self.account)


class OwnerStep(StepPage):
    """Who owns it and, for an organization, who signs for it, on one page (the user, 2026-12-19: shorter and
    friendlier): why we ask in one sentence, the optional details folded away. Stored as before: the owner's part and
    the representative's, so the representative's own step is skipped."""

    step = onboarding.OWNER
    title = _("Who owns the stations?")
    summary = _("Why we ask: so that we may legally play your content on the website and in the apps. We don’t "
                "publish these details.")
    template_name = 'partners/onboarding/owner.html'
    form_class = OwnerStepForm

    def get_initial(self):
        given = self.given()
        given['country'] = given.get('country') or 'România'
        return {**given, 'with_representative': True}

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), 'kind': self.agreement.kind}  # a station's rights or a producer's

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        form = context['form']
        # The optional details open when one has a problem or a value other than the default country.
        folded = ('registration_number', 'address', 'country', 'representative_phone')
        context['details_open'] = any(form[name].errors for name in folded) or any(
            (form[name].value() or '') not in ('', 'România') for name in folded)
        if self.agreement.kind != AgreementKind.STATION:
            context['title'] = _("Who is the owner?")
        return context

    def form_valid(self, form):
        for part, values in form.parts().items():
            onboarding.save(self.account, part, values)
        return super().form_valid(form)


class RepresentativeStep(StepPage):
    step = onboarding.REPRESENTATIVE
    title = _("Who represents the owner?")
    summary = _('The person who agrees with the terms on behalf of the organization.')
    form_class = RepresentativeForm

    def applies(self):
        return onboarding.needs_representative(self.given())

    def get_initial(self):
        return self.given()

    def get_context_data(self, **kwargs):
        return {**super().get_context_data(**kwargs), 'submit': _('Continue')}

    def form_valid(self, form):
        onboarding.save(self.account, onboarding.REPRESENTATIVE, {name: form.cleaned_data.get(name, '')
                                                                  for name in form.specs})
        return super().form_valid(form)


class TermsStep(StepPage):
    step = onboarding.TERMS
    title = _('Accept the terms')
    summary = _("So that Radio Creștin keeps playing your content on the website and in the apps, we need the "
                "owner's agreement.")
    template_name = 'partners/onboarding/terms.html'
    form_class = TermsForm

    def version(self):
        return terms.current(self.agreement.kind)

    def get_form_kwargs(self):
        version = self.version()
        return {**super().get_form_kwargs(),
                'consents': terms.consents_for(self.agreement, version) if version else []}

    def get_context_data(self, **kwargs):
        return {**super().get_context_data(**kwargs), 'version': self.version(),
                'signer': onboarding.signer(self.account)}

    def form_valid(self, form):
        version = self.version()
        if version is None:
            return self.form_invalid(form)
        onboarding.finish(self.account, version, evidence.from_request(self.request), form.ticked())
        messages.success(self.request, gettext('Thank you! Your account is ready.'))
        if self.agreement.kind == AgreementKind.STATION and rc.stations_of(self.agreement):
            return redirect('admin:partners_partnerstation_changelist')  # each station waits for its review there
        return redirect('admin:index')


def old_guide(request, station_id=None):
    """The stations guide's addresses (2026-12-11, gone: the user reviews each station from its page): the station's
    page with its review (a station already reviewed just opens), or My stations."""
    if station_id is None:
        return redirect('admin:partners_partnerstation_changelist')
    return redirect(review_page_url(station_id))
