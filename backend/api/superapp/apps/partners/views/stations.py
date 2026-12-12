"""The pages of one of "My stations" beside its record page (admin/partner_stations.py adds them to its URLs):
changing a section of its details, asking to remove it, and the new logo waiting for review (its review:
views/station_review.py). Each records an answer for staff's review; nothing changes the station itself."""
from django import forms

from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.ui import containers, record_views
from superapp.apps.admin_portal.ui.pages import Crumb
from superapp.apps.admin_portal.ui.views import UIFormPage, UIPage
from superapp.apps.radio_crestin.models import AgreementKind
from superapp.apps.radio_crestin.services import agreement_artwork
from superapp.apps.radio_crestin.services import agreements as rc
from superapp.apps.radio_crestin.widgets import StreamCheckPolicyMixin

from ..forms import STATION_SECTIONS, StationForm, only_fields, show_logo
from ..partner_admin import partner_view
from ..models import StationReviewKind
from ..services import answers, evidence, station_reviews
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
    """Its details as listeners see them, the base of a section's dialog (StationSectionPage) and of its review
    (StationReviewPage); the stream address is played and checked in the browser (hence the page's policy). In a
    container it answers the container's body and, saved, closes it (the page's sections load again, with the toast);
    without JavaScript it is a page. The whole form on its own is gone (the user, 2026-12-12: each section's pencil
    changes it): only the old `<id>/details/` page's form (2026-12-11), posted, still saves."""

    title = _('Change details')
    summary = _("Update any details that are out of date. We review changes before publishing them on the website "
                "and in the apps.")
    template_name = 'partners/admin/station.html'
    form_class = StationForm

    def in_drawer(self) -> bool:
        return bool(containers.container_of(self.request))

    def get_template_names(self):
        return ['partners/admin/station_drawer.html'] if self.in_drawer() else super().get_template_names()

    def form_invalid(self, form):
        response = super().form_invalid(form)
        return containers.invalid(response) if self.in_drawer() else response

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

    def values(self, form) -> dict:
        """Every field of the station's answer: the form's, and what stands for the fields it doesn't ask."""
        standing = self.get_initial()
        return {name: form.cleaned_data.get(name, '') if name in form.fields else standing.get(name, '')
                for name in rc.PORTAL_STATION_FIELDS}

    def save(self, form, kind=StationReviewKind.SAVED):
        """An answer for staff's review, and the station counts as reviewed (it leaves My stations' "To review" tab
        and count): saved, or, from its review, confirmed."""
        proof = evidence.from_request(self.request)
        answers.save_station(self.agreement, self.station, self.values(form), proof,
                             artwork=form.cleaned_data.get('logo'))
        station_reviews.record(self.account, self.station, kind, proof)

    def form_valid(self, form):
        self.save(form)
        messages.success(self.request, str(SAVED))
        return containers.saved() if self.in_drawer() else redirect(self.record_url())


@partner_view
class StationSectionPage(StationEditPage):
    """One section of the station's page in a dialog (the user: "editing a page section to open it in a modal"; its
    pencil, admin/partner_stations.py partner_section_url): only that section's fields (forms.STATION_SECTIONS),
    the others kept as they stand. Saved like the whole form: an answer for staff's review, and the station counts as
    reviewed; the dialog closes and the page's sections load again. Without JavaScript it is a page."""

    TITLES = {'public': _('Public details'), 'listening': _('Listening')}

    def dispatch(self, request, *args, **kwargs):
        self.section = kwargs.get('section', '')
        if self.section not in STATION_SECTIONS:
            raise Http404
        return super().dispatch(request, *args, **kwargs)

    def get_title(self):
        return self.TITLES[self.section]

    def get_form(self, form_class=None):
        return only_fields(super().get_form(form_class), STATION_SECTIONS[self.section])

    def get_context_data(self, **kwargs):
        return {**super().get_context_data(**kwargs), 'dialog_size': 'md'}


@partner_view
class StationRemovePage(OneStationMixin, UIPage):
    """"Ask to remove": a small dialog naming what happens, then a removal request for staff's review."""

    title = _("Request removal")

    def get(self, request, *args, **kwargs):
        return self.dialog(forms.Form())

    def post(self, request, *args, **kwargs):
        form = forms.Form(request.POST)
        if not can_ask_to_remove(self.agreement, self.station):
            form.add_error(None, gettext("You’ve already requested removal or this is your only station."))
        if not form.is_valid():
            return self.dialog(form)
        answers.save_station(self.agreement, self.station, {}, evidence.from_request(request), remove=True)
        toast = gettext("We’ve received your request to remove %(title)s. We’ll review it within 7 days.") % {
            'title': self.station.title}
        return record_views.saved_response(self.model_admin, request, self.station, toast=toast)

    def dialog(self, form):
        return record_views.dialog_response(self.request, {
            **self.get_context_data(),
            'title': gettext('Remove %(title)s?') % {'title': self.station.title},
            'notice': gettext("We’ll review your request and remove the station from the Radio Creștin website and "
                              "apps within 7 days. Saving the station details again before then cancels your "
                              "request."),
            'form': form, 'url': self.request.get_full_path(), 'cancel': self.record_url(),
            'submit': gettext("Request removal"), 'danger': True, 'opts': self.model_admin.opts, 'original': self.station,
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
