"""A station's review ("Check this station": the station page's next step while the station waits for its owner's
review, services/station_reviews.py): a dialog with every detail the owner answers for, each an input filled in with
what stands (the user, 2026-12-12: "all the fields should be directly editable"), the section dialogs' widgets and
checks, its problems kept in the dialog. „Confirm datele” records it in one step: what changed is saved as an answer
for staff's review (as a section's dialog saves it) and the review is recorded as confirmed (the lead, 2026-12-12);
nothing changed, only the review is (no answer, no email). It opens only from the station page's button, never by
itself (the user, 2026-12-12). Without JavaScript it is a page. A station that waited leads on to the next one, the
last one Home (views/guide.py)."""
from urllib.parse import urlencode

from django.contrib import messages
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.ui import containers

from ..forms import StationForm, station_skeleton
from ..models import StationReviewKind
from ..partner_admin import partner_view
from ..services import evidence, station_reviews
from . import guide
from .pages import SAVED
from .stations import StationEditPage

TEMPLATE = 'partners/admin/station_review.html'


def review_page_url(station_id) -> str:
    """The station's page, where its review waits under the song playing."""
    return reverse('admin:partners_partnerstation_change', args=(station_id,))


def review_url(station_id) -> str:
    return reverse('admin:partners_partnerstation_confirm', args=(station_id,))


def review_skeleton() -> str:
    """The review's form while it loads (admin_portal containers.skeleton's words)."""
    return station_skeleton(StationForm(), contacts_note=False)


def same(values: dict, standing: dict) -> bool:
    """Nothing changed: each value as it stands, spaces and line breaks aside (as the form cleans them)."""
    def plain(value):
        return ' '.join(str(value or '').split())

    return all(plain(value) == plain(standing.get(name)) for name, value in values.items())


@partner_view
class StationReviewPage(StationEditPage):
    """GET: the review's form, in the dialog. POST („Confirm datele”): saved and reviewed, or confirmed; then the
    station's page loads again, the sidebar's count with it."""

    title = _("Check the station's details")
    summary = _("This is what listeners see on the website and in the apps. Correct what is out of date, then "
                "confirm.")

    def get_template_names(self):
        return [TEMPLATE] if self.in_drawer() else super().get_template_names()

    def get_context_data(self, **kwargs):
        return {**super().get_context_data(**kwargs), 'summary': self.summary, 'submit': _("I confirm the details")}

    def form_valid(self, form):
        """Saved or confirmed. A station that waited for this review leads on (views/guide.py): to its page with what
        happened and "Next station →", or, the last one, Home (its numbers, then Announcements)."""
        waited = station_reviews.is_pending(self.station)
        changed = form.cleaned_data.get('logo') is not None or not same(self.values(form), self.get_initial())
        if changed:
            self.save(form, StationReviewKind.CONFIRMED)
        elif waited:
            station_reviews.confirm(self.account, self.station, evidence.from_request(self.request))
        if waited:
            if station_reviews.next_pending(self.station.owner) is None:
                url = f"{reverse('admin:index')}?{urlencode({guide.CHECKED: guide.ALL_CHECKED})}"
            else:
                url = f"{self.record_url()}?{urlencode({guide.CHECKED: guide.CHANGED if changed else guide.SAME})}"
        else:
            url = self.record_url()
            messages.success(self.request, str(SAVED) if changed else gettext(
                "Thank you for checking the details for %(title)s.") % {'title': self.station.title})
        return containers.go(url) if self.in_drawer() else redirect(url)
