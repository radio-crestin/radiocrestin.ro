"""The first steps after the password, and the stations guide after them: pages in the sign-in card (the admin's
account pages: no sidebar, no top bar; templates/partners/onboarding/), one section each, under a stepper.

The order is services/onboarding.py's; the guard sends a partner on its first steps to the step it is on. A step
done before the terms can be opened again (the stepper links it) and changed. The guide isn't a forced step."""
from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy
from django.views.generic import FormView, View

from superapp.apps.radio_crestin.models import AgreementKind
from superapp.apps.radio_crestin.services import agreement_artwork
from superapp.apps.radio_crestin.services import agreements as rc
from superapp.apps.radio_crestin.widgets import StreamCheckPolicyMixin

from .. import access
from ..forms import OwnerForm, RepresentativeForm, StationForm, TermsForm, large_inputs, show_logo
from ..services import answers, evidence, onboarding, terms
from .pages import STEP_PAGES, current_step, step_url

# The steps' names in the stepper (their own context: "Owner" here is the partner's word, "Titular").
LABELS = {
    onboarding.PASSWORD: pgettext_lazy('partner first steps', 'Password'),
    onboarding.OWNER: pgettext_lazy('partner first steps', 'Owner'),
    onboarding.REPRESENTATIVE: pgettext_lazy('partner first steps', 'Representative'),
    onboarding.TERMS: pgettext_lazy('partner first steps', 'Terms'),
    onboarding.STATIONS: pgettext_lazy('partner first steps', 'Stations'),
}
FIRST_STEPS = (onboarding.OWNER, onboarding.REPRESENTATIVE, onboarding.TERMS)


def stepper(kind: str, current: str, given: dict | None = None, *, open_steps=()) -> list[dict]:
    """The steps a partner of this kind goes through (the representative unless the owner is a person), each done,
    current or to come; `open_steps` are links (done steps that can be changed)."""
    names = [onboarding.PASSWORD, onboarding.OWNER]
    if onboarding.needs_representative(given):
        names.append(onboarding.REPRESENTATIVE)
    names.append(onboarding.TERMS)
    if kind == AgreementKind.STATION:
        names.append(onboarding.STATIONS)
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
    step = onboarding.OWNER
    title = _('Who owns it')
    summary = _('The owner who agrees with Radio Creștin. These details are not published.')
    template_name = 'partners/onboarding/owner.html'
    form_class = OwnerForm

    def get_initial(self):
        given = self.given()
        given['country'] = given.get('country') or 'România'
        return given

    def form_valid(self, form):
        onboarding.save(self.account, onboarding.OWNER, {name: form.cleaned_data.get(name, '')
                                                         for name in form.specs})
        return super().form_valid(form)


class RepresentativeStep(StepPage):
    step = onboarding.REPRESENTATIVE
    title = _('Who represents it')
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
        if onboarding.stations_left(self.account):
            return redirect('admin:partners_start_stations')
        messages.success(self.request, gettext('Thank you! Your account is ready.'))
        return redirect('admin:index')


# The stations guide ----------------------------------------------------------------------------------------

class GuideMixin:
    """After the first steps, for a station owner (another partner: 404; one still on its steps: to its step)."""

    def dispatch(self, request, *args, **kwargs):
        if self.agreement.kind != AgreementKind.STATION:
            raise Http404
        if current_step(self.account) is not None:
            return redirect(step_url(self.account))
        return super().dispatch(request, *args, **kwargs)


class GuideStart(CardPage, GuideMixin, View):
    """The guide's way in (after the terms, and Home's card): the first station not gone through yet."""

    def get(self, request):
        left = onboarding.stations_left(self.account)
        if not left:
            return redirect('admin:index')
        return redirect('admin:partners_start_station', station_id=left[0].pk)


class GuideStationPage(StreamCheckPolicyMixin, CardPage, GuideMixin, FormView):
    """One station of the guide: its details as listeners see them ("Save and continue": an answer for staff's
    review, as "Change details"), or "Later"; then the next one, and Home after the last."""

    template_name = 'partners/onboarding/station.html'
    form_class = StationForm
    title = _('Check your stations')

    def dispatch(self, request, *args, **kwargs):
        self.stations = onboarding.guide_stations(self.account)
        self.station = next((station for station in self.stations if station.pk == kwargs['station_id']), None)
        if self.station is None:
            raise Http404
        return super().dispatch(request, *args, **kwargs)

    def get_initial(self):
        return answers.station_values(self.agreement, self.station)

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        pending = self.agreement.to_review and agreement_artwork.pending_station(self.agreement, self.station)
        show_logo(form, 'logo', subject=self.station.title, current_url=self.station.thumbnail_url,
                  pending_url=reverse('admin:partners_partnerstation_logo', args=(self.station.pk,))
                  if pending else '')
        return form

    def get_context_data(self, **kwargs):
        return {**super().get_context_data(**kwargs), 'station': self.station,
                'position': self.stations.index(self.station) + 1, 'total': len(self.stations),
                'steps': stepper(self.agreement.kind, onboarding.STATIONS)}

    def post(self, request, *args, **kwargs):
        if 'later' in request.POST:
            return self.next_station()
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        values = {name: form.cleaned_data.get(name, '') for name in rc.STATION_FIELDS}
        answers.save_station(self.agreement, self.station, values, evidence.from_request(self.request),
                             artwork=form.cleaned_data.get('logo'))
        return self.next_station()

    def next_station(self):
        onboarding.mark_guided(self.account, self.station)
        if onboarding.stations_left(self.account):
            return redirect('admin:partners_start_stations')
        messages.success(self.request, gettext('Thank you! We check the changes you sent before they show. You can '
                                               'change your stations any time under My stations.'))
        return redirect('admin:index')
