"""The pages of one of "My stations" beside its record page (admin/partner_stations.py adds them to its URLs):
changing its details, asking to remove it, and the new logo waiting for review. Each records an answer for staff's
review; nothing changes the station itself."""
from django import forms
from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.ui import record_views
from superapp.apps.admin_portal.ui.pages import Crumb
from superapp.apps.admin_portal.ui.views import UIFormPage, UIPage
from superapp.apps.radio_crestin.models import AgreementKind
from superapp.apps.radio_crestin.services import agreement_artwork
from superapp.apps.radio_crestin.services import agreements as rc
from superapp.apps.radio_crestin.widgets import StreamCheckPolicyMixin

from ..forms import StationForm, show_logo
from ..partner_admin import partner_view
from ..services import answers, evidence
from .details import picture
from .pages import SAVED, PartnerPageMixin


class OneStationMixin(PartnerPageMixin):
    """One of the partner's stations (its admin's queryset: another partner's is a 404)."""

    kind = AgreementKind.STATION
    model_admin = None

    def dispatch(self, request, *args, **kwargs):
        if self.account is not None:
            try:
                self.station = get_object_or_404(self.model_admin.get_queryset(request), pk=kwargs['object_id'])
            except (ValueError, TypeError) as error:
                raise Http404 from error
        return super().dispatch(request, *args, **kwargs)

    def record_url(self) -> str:
        return reverse('admin:partners_partnerstation_change', args=(self.station.pk,))

    def get_breadcrumbs(self):
        return [Crumb(_('My stations'), reverse('admin:partners_partnerstation_changelist')),
                Crumb(self.station.title, self.record_url())]


@partner_view
class StationEditPage(StreamCheckPolicyMixin, OneStationMixin, UIFormPage):
    """Its details as listeners see them; the stream address is played and checked in the browser (hence the page's
    policy)."""

    title = _('Change details')
    summary = _('Change what needs changing. We check changes before they show on the website and in the apps.')
    template_name = 'partners/admin/station.html'
    form_class = StationForm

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
                'removal': answers.pending_removal(self.agreement, self.station), 'cancel': self.record_url()}

    def form_valid(self, form):
        values = {name: form.cleaned_data.get(name, '') for name in rc.STATION_FIELDS}
        answers.save_station(self.agreement, self.station, values, evidence.from_request(self.request),
                             artwork=form.cleaned_data.get('logo'))
        messages.success(self.request, str(SAVED))
        return redirect(self.record_url())


@partner_view
class StationRemovePage(OneStationMixin, UIPage):
    """"Ask to remove": a small dialog naming what happens, then a removal request for staff's review."""

    title = _('Ask to remove')

    def get(self, request, *args, **kwargs):
        return self.dialog(forms.Form())

    def post(self, request, *args, **kwargs):
        form = forms.Form(request.POST)
        if not can_ask_to_remove(self.agreement, self.station):
            form.add_error(None, gettext('This station is already waiting to be removed, or it is your only one.'))
        if not form.is_valid():
            return self.dialog(form)
        answers.save_station(self.agreement, self.station, {}, evidence.from_request(request), remove=True)
        toast = gettext('We have the request to remove %(title)s. We check it within 7 days.') % {
            'title': self.station.title}
        return record_views.saved_response(self.model_admin, request, self.station, toast=toast)

    def dialog(self, form):
        return record_views.dialog_response(self.request, {
            **self.get_context_data(),
            'title': gettext('Remove %(title)s?') % {'title': self.station.title},
            'notice': gettext("We take it off the Radio Creștin website and apps once we check the request, within 7 "
                         "days. Saving its details again before then cancels the request."),
            'form': form, 'url': self.request.get_full_path(), 'cancel': self.record_url(),
            'submit': gettext('Ask to remove'), 'danger': True, 'opts': self.model_admin.opts, 'original': self.station,
        })


def can_ask_to_remove(agreement, station) -> bool:
    """Not while a removal waits, and never the owner's only station (deleting the account is that)."""
    return not answers.pending_removal(agreement, station) and len(rc.stations_of(agreement)) > 1


@partner_view
class StationLogoPage(OneStationMixin, UIPage):
    """The new logo the partner sent and nobody reviewed yet, from private storage."""

    title = _('New logo')

    def get(self, request, *args, **kwargs):
        return picture(agreement_artwork.pending_station(self.agreement, self.station))
