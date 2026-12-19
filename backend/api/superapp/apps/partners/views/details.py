"""A partner's details beside its stations: the owner's public contacts, stations to add (station owners), and a music
producer's details. Every change is recorded as an answer for staff's review (services/answers.py)."""
from django.contrib import messages
from django.http import Http404, HttpResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.ui.pages import Crumb
from superapp.apps.admin_portal.ui.views import UIFormPage, UIPage
from superapp.apps.radio_crestin.models import AgreementKind
from superapp.apps.radio_crestin.services import agreement_artwork

from ..forms import ContactsForm, NewStationForm, ProducerForm, show_logo
from ..partner_admin import partner_view
from ..services import answers, evidence
from .pages import SAVED, PartnerPageMixin, SectionDialogMixin

MY_STATIONS = 'admin:partners_partnerstation_changelist'


def picture(holder) -> HttpResponse:
    """A picture a partner sent and nobody reviewed yet, from private storage: an image, nothing else."""
    if holder is None or not holder.artwork:
        raise Http404
    with holder.artwork.open('rb') as file:
        response = HttpResponse(file.read(), content_type='image/png')
    response['X-Content-Type-Options'] = 'nosniff'
    response['Content-Security-Policy'] = "default-src 'none'"
    return response


class StationOwnerPageMixin(PartnerPageMixin):
    kind = AgreementKind.STATION

    def dispatch(self, request, *args, **kwargs):
        if self.agreement is not None and not self.agreement.owner_id:
            raise Http404
        return super().dispatch(request, *args, **kwargs)


@partner_view
class ContactsPage(SectionDialogMixin, StationOwnerPageMixin, UIFormPage):
    title = _('Public contacts')
    section = 'contacts'
    summary = _("Shown for your stations that have no contact details of their own.")
    template_name = 'partners/admin/form.html'
    form_class = ContactsForm

    def get_breadcrumbs(self):  # a section of "My account", changed here
        return [Crumb(_('My account'), reverse('admin:partners_account'))]

    def get_initial(self):
        return answers.owner_contacts(self.agreement)

    def get_context_data(self, **kwargs):
        return {**super().get_context_data(**kwargs), 'submit': _('Save contacts'),
                'cancel': reverse('admin:partners_account')}

    def form_valid(self, form):
        answers.save_contacts(self.agreement, form.cleaned_data, evidence.from_request(self.request))
        return self.saved_section(SAVED)


@partner_view
class NewStationPage(StationOwnerPageMixin, UIFormPage):
    """A station to add: it becomes a "New station" contact message for staff, linked to the owner."""

    title = _('Add a station')
    summary = _("Have more stations to add to Radio Creștin? Send us their details and we’ll add them after "
                "reviewing them.")
    template_name = 'partners/admin/new_station.html'
    form_class = NewStationForm

    def get_breadcrumbs(self):
        return [Crumb(_('My stations'), reverse(MY_STATIONS))]

    def get_context_data(self, **kwargs):
        return {**super().get_context_data(**kwargs), 'open_requests': list(answers.open_new_stations(self.agreement)),
                'can_add': answers.can_ask_to_add(self.agreement), 'max_new': answers.MAX_OPEN_NEW_STATIONS,
                'submit': _("Submit station request")}

    def post(self, request, *args, **kwargs):
        if not answers.can_ask_to_add(self.agreement):
            messages.error(request, gettext('You can have at most %(count)d requests in review. Write to us at '
                                       'contact@radiocrestin.ro for more.') % {'count': answers.MAX_OPEN_NEW_STATIONS})
            return redirect('admin:partners_new_station')
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        answers.ask_to_add(self.agreement, form.result, evidence.from_request(self.request))
        messages.success(self.request, gettext("We’ve received your request for %(name)s. We’ll email you after we "
                                               "review it.") % {
            'name': form.result.data.get('station_name')})
        return redirect(MY_STATIONS)


@partner_view
class ProducerPage(PartnerPageMixin, UIFormPage):
    """A music producer's public details and where we find its songs."""

    kind = AgreementKind.PRODUCER
    title = _('My details')
    summary = _("This is how your profile appears in the apps. We review changes before publishing them.")
    template_name = 'partners/admin/form.html'
    form_class = ProducerForm

    def get_initial(self):
        return answers.producer_values(self.agreement)

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        pending = self.agreement.to_review and agreement_artwork.pending_answer(self.agreement) is not None
        artist = self.agreement.artist if self.agreement.artist_id is not None else None
        show_logo(form, 'picture', subject=self.agreement.title, current_url=artist.thumbnail_url if artist else '',
                  pending_url=reverse('admin:partners_producer_picture') if pending else '')
        return form

    def get_context_data(self, **kwargs):
        return {**super().get_context_data(**kwargs), 'submit': _('Save details'),
                'in_review': self.agreement.to_review}

    def form_valid(self, form):
        values = {name: form.cleaned_data.get(name, '') for name in answers.PRODUCER_PUBLIC}
        answers.save_producer(self.agreement, values, evidence.from_request(self.request),
                              artwork=form.cleaned_data.get('picture'))
        messages.success(self.request, str(SAVED))
        return redirect('admin:partners_producer')


@partner_view
class ProducerPicturePage(PartnerPageMixin, UIPage):
    """The new picture the producer sent and nobody reviewed yet."""

    kind = AgreementKind.PRODUCER
    title = _('New picture')

    def get(self, request, *args, **kwargs):
        return picture(agreement_artwork.pending_answer(self.agreement))
