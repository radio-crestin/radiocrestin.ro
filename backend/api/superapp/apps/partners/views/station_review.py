"""A station's review ("Check this station": the station page's next step while the station waits for its owner's
review, services/station_reviews.py): a dialog with every detail the owner answers for, as listeners see them, each
with its way to change it (its section's dialog; what we set, by email), then „Datele sunt corecte” (all of them are
correct: recorded today, as before) or „Modific datele” (the whole form, in the drawer). The station page opens it
at once from `?review=1` (review_page_url: My stations' rows and Home's card of a station that waits). Without
JavaScript it is a page."""
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

from django.contrib import messages
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils.html import format_html
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.ui import containers, record_views
from superapp.apps.admin_portal.ui.containers import EDIT_VAR
from superapp.apps.admin_portal.ui.views import UIPage
from superapp.apps.radio_crestin.admin import station_display as show
from superapp.apps.radio_crestin.admin.station_sections import LISTENING, PUBLIC_DETAILS, external, with_owners

from ..forms import STATION_SECTIONS, StationForm, only_fields, station_skeleton
from ..partner_admin import partner_view
from ..services import evidence, station_reviews
from .stations import OneStationMixin

REVIEW_VAR = 'review'
CONTACT_EMAIL = 'contact@radiocrestin.ro'
TEMPLATE = 'partners/admin/station_review.html'
SKELETON_ROWS = 7  # the review's height in plain field rows (admin_portal containers.skeleton), while it loads
ROWS_TEMPLATE = 'partners/admin/station_review_rows.html'


@dataclass(frozen=True)
class ReviewRow:
    """One detail as listeners see it (text or HTML; None: "—"), a line under it, and where it changes: a section's
    dialog (`fix`, with its form's skeleton: `rows`), or an email to us (`by_email`)."""

    label: Any
    value: Any = None
    hint: Any = ''
    fix: str = ''
    rows: str = ''
    by_email: bool = False
    long: bool = False  # a text folded after three lines


@dataclass(frozen=True)
class ReviewGroup:
    title: Any
    rows: list[ReviewRow] = field(default_factory=list)
    note: Any = ''


def review_page_url(station_id) -> str:
    """The station's page with its review open (a station already reviewed just opens its page)."""
    return f"{reverse('admin:partners_partnerstation_change', args=(station_id,))}?{REVIEW_VAR}=1"


def review_url(station_id) -> str:
    return reverse('admin:partners_partnerstation_confirm', args=(station_id,))


def review_groups(station) -> list[ReviewGroup]:
    """What the owner answers for, in the station page's order: Public details (the name first), then Listening."""

    def section(key):
        return {'fix': reverse('admin:partners_partnerstation_section', args=(station.pk, key)),
                'rows': station_skeleton(only_fields(StationForm(), STATION_SECTIONS[key]))}

    public, email = section('public'), {'fix': write_to_us(station), 'by_email': True}
    owner = station.owner
    rows = [ReviewRow(_("Station's name"), station.title, **section('name')),
            ReviewRow(_("Station's logo"), logo(station), **public),
            ReviewRow(_("Website"), external(station.website), **public)]
    for label, own, owners in ((_("Email"), station.email, getattr(owner, 'public_email', '')),
                               (_("Public phone"), station.phone, getattr(owner, 'phone', '')),
                               (_("WhatsApp"), station.whatsapp, getattr(owner, 'whatsapp', ''))):
        value, hint = with_owners(own, owners, _("From your public contacts: the station has none of its own"))
        rows.append(ReviewRow(label, value, hint=hint, **public))
    page = station.facebook_page_id
    rows += [
        ReviewRow(_("Facebook page"), external(f'https://www.facebook.com/{page}', page) if page else None, **public),
        ReviewRow(_("Description"), station.description or None, long=True, **email),
        ReviewRow(_("Description button"), external(station.description_link, station.description_action_title),
                  **email),
        ReviewRow(_("RSS feed"), external(station.rss_feed), **email),
    ]
    listening = [ReviewRow(_("Stream URL"), external(station.stream_url), **section('listening'))]
    return [ReviewGroup(PUBLIC_DETAILS, rows, note=_("We set the description, its button and the RSS feed for you. "
                                                     "To change them, write to us at %(email)s.") % {
                                                         'email': CONTACT_EMAIL}),
            ReviewGroup(LISTENING, listening)]


def logo(station):
    """The logo listeners see (the header's: station_display.station_logo)."""
    url = show.station_logo(station)
    return format_html('<img class="rc-review-logo" src="{}" alt="" width="40" height="40">', url) if url else None


def write_to_us(station) -> str:
    subject = gettext("Changes for %(title)s") % {'title': station.title}
    return f'mailto:{CONTACT_EMAIL}?subject={quote(subject)}'


@partner_view
class StationReviewPage(OneStationMixin, UIPage):
    """GET: the review's dialog. POST („Datele sunt corecte”): the owner checked the details and changes nothing,
    recorded once (services/station_reviews.py); then the station's page loads again, its count in the sidebar too."""

    title = _("Check the station's details")

    def get(self, request, *args, **kwargs):
        context = {
            **self.get_context_data(), 'title': self.title, 'eyebrow': self.station.title,
            'summary': _("This is what listeners see on the website and in the apps. Confirm the details if they "
                         "are correct, or change what is out of date."),
            'groups': review_groups(self.station), 'url': review_url(self.station.pk),
            'edit_url': f"{self.record_url()}?{EDIT_VAR}=1", 'edit_rows': station_skeleton(StationForm()),
            'submit': _('The details are correct'), 'cancel': self.record_url(), 'size': 'md',
            'template': ROWS_TEMPLATE,
        }
        if containers.container_of(request):
            return TemplateResponse(request, TEMPLATE, context)
        return record_views.dialog_response(request, context)  # a page: the rows, Cancel and the primary

    def post(self, request, *args, **kwargs):
        if station_reviews.is_pending(self.station):
            station_reviews.confirm(self.account, self.station, evidence.from_request(request))
        messages.success(request, gettext("Thank you for checking the details for %(title)s.") % {
            'title': self.station.title})
        if containers.container_of(request):
            return containers.go(self.record_url())
        return redirect(self.record_url())
