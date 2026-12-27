"""A new station owner's guided path after sign-up (the user, 2026-12-19, RADIO-040's suggestions 2-4 and 8, then its
own last step), each piece driven by services/station_reviews.py's one definition of a station checked:

1. My stations opens as a checklist ("One more step: check your 3 stations") while a station waits: a progress bar,
   the next station's button and each station (StationsGuidePage); the list's tabs, filters and statistics columns,
   empty for a new partner, come once every station is checked.
2. Home shows the same checklist ("First steps") instead of its empty statistics, under "Welcome" (views/home.py).
3. „Confirm datele” leads to the station's page with what happened, the progress and "Next station: … →"
   (`checked_step`, from views/station_review.py's redirect); the last one leads Home (`ALL_CHECKED`), whose note
   leads on to Announcements, where a short explainer opens the first time (views/announcements.py).

Every page says the progress the same way: "1 of 3 stations checked" (`station_reviews.progress_words`)."""
from django.urls import reverse
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _
from django.utils.translation import ngettext, pgettext_lazy

from superapp.apps.admin_portal.templatetags.ui import pill
from superapp.apps.admin_portal.ui.pages import Action, NextStep
from superapp.apps.admin_portal.ui.views import UIPage
from superapp.apps.radio_crestin.admin import station_display as show

from ..access import account_for
from ..partner_admin import partner_view
from ..services import station_reviews
from .pages import PartnerPageMixin

CSS = 'partners/guide.css'
CHECKED = 'checked'  # the station page's ?checked=: the review just done ("changed": changes sent; "same": confirmed)
CHANGED, SAME = 'changed', 'same'
ALL_CHECKED = 'all'  # Home's ?checked=all: the last station was just checked


def station_url(station_id) -> str:
    return reverse('admin:partners_partnerstation_change', args=(station_id,))


def announcements_url() -> str:
    return reverse('admin:partners_partnerannouncement_changelist')


def next_label(guide) -> str:
    """The guide's button: "Start with Radio Exemplu" before any station is checked, then "Next station: …"."""
    if guide.checked == 0:
        return gettext('Start with %(title)s') % {'title': guide.next.title}
    return gettext('Next station: %(title)s') % {'title': guide.next.title}


def checklist(guide, *, heading, text) -> dict:
    """The checklist card's context (partners/admin/stations_guide.html): its words, the next station's button, the
    progress, and a row per station (its logo, name, its state under the name, a button)."""
    following = guide.next
    rows = [{
        'title': station.title, 'url': station_url(station.pk), 'logo': show.picture(show.station_logo(station), 32),
        'site': (station.website or '').split('//')[-1].removeprefix('www.').rstrip('/'),
        'done': done, 'next': station == following,
        'state': pill('ok', pgettext_lazy('a station, from the checklist', 'Checked')) if done else pill('info', _('To check')),
    } for station, done in guide.stations]
    return {'heading': heading, 'text': text, 'guide': guide, 'rows': rows,
            'next_url': station_url(following.pk), 'next_label': next_label(guide)}


def my_stations_checklist(guide) -> dict:
    if guide.checked == 0:
        heading = ngettext('One more step: check your station', 'One more step: check your %(count)d stations',
                           guide.total) % {'count': guide.total}
    else:
        heading = ngettext('%(count)d station left to check', '%(count)d stations left to check',
                           guide.left) % {'count': guide.left}
    return checklist(guide, heading=heading, text=_("Listeners see these details on the website and in the apps. "
                                                    "It takes about a minute per station."))


def home_checklist(guide) -> dict:
    return checklist(guide, heading=_('First steps'),
                     text=ngettext("Check what listeners see of your station: then its numbers appear here.",
                                   "Check what listeners see of each of your stations: then their numbers appear "
                                   "here.", guide.total))


@partner_view
class StationsGuidePage(PartnerPageMixin, UIPage):
    """My stations while a station waits for its review (PartnerStationAdmin.changelist_view hands it over): the
    checklist instead of the list, with "Add a station" as the list has it."""

    title = _('My stations')
    summary = _("These details appear on the website and in the apps. We review changes before publishing them.")
    template_name = 'partners/admin/stations_guide_page.html'
    boost_safe = False  # its stylesheet is in its head
    guide = None
    model_admin = None

    def get_actions(self):
        return self.model_admin.get_ui_actions(self.request) if self.model_admin is not None else []

    def get_context_data(self, **kwargs):
        return {**super().get_context_data(**kwargs), 'checklist': my_stations_checklist(self.guide),
                'guide_css': CSS}


def checked_step(request, station) -> NextStep | None:
    """The station's page right after its review (?checked=): what happened, the progress across the owner's
    stations and the next one to check; None for any other visit, or a station still waiting."""
    kind = request.GET.get(CHECKED)
    if kind not in (CHANGED, SAME) or station_reviews.is_pending(station):
        return None
    owner = station.owner
    checked, total = station_reviews.progress(owner)
    following = station_reviews.next_pending(owner)
    if kind == CHANGED:
        text = _("We received your changes and will approve them soon. Until then, listeners see the details below.")
    else:
        text = _("Thank you: the details are confirmed.")
    action = None
    if following is not None:
        action = Action(gettext('Next station: %(title)s') % {'title': following.title},
                        href=station_url(following.pk), icon='arrow', variant='primary')
    several = total > 1
    return NextStep(gettext('%(title)s is checked') % {'title': station.title}, text, action=action, tone='ok',
                    progress=station_reviews.progress_words(checked, total) if several else '',
                    percent=100 * checked / total if several else None)


def all_checked_note(request) -> dict | None:
    """Home's note right after the last station was checked (?checked=all): the numbers are here, and next comes
    Announcements."""
    if request.GET.get(CHECKED) != ALL_CHECKED or account_for(request) is None:
        return None
    owner = account_for(request).agreement.owner
    checked, total = station_reviews.progress(owner)
    if not total or checked < total:
        return None
    heading = ngettext('Your station is checked', 'All %(count)d of your stations are checked', total) % {
        'count': total}
    return {'heading': heading, 'url': announcements_url(),
            'text': _("Here you see your listeners; each day's numbers come the following day. Next: tell your "
                      "listeners what's new with an announcement.")}

