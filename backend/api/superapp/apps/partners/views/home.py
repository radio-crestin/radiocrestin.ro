"""A partner's home in the admin (/portal/; radio_crestin/views/overview.py hands it partners): a station owner's
dashboard (dashboard_widgets.py) for all its stations, or for the one the URL names (`?station=<id>`; another's
station is a 404), picked with the "Station" chip in the toolbar's row; a music producer's has no numbers yet. A new
terms version waiting for the partner's answer shows above it (views/pages.py terms_banner). A station owner whose
stations still wait for its review sees "Welcome" and their checklist instead of the statistics, empty until then
(views/guide.py); right after the last one, a note leads on to Announcements."""
import json

from django.urls import reverse
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy

from superapp.apps.admin_portal.ui.dashboard.filters import DashboardFilters
from superapp.apps.admin_portal.ui.dashboard.views import board
from superapp.apps.admin_portal.ui.pages import PageHeader
from superapp.apps.radio_crestin.admin.picture_cells import thumb

from .. import access
from ..dashboard_widgets import PAGE
from ..services import station_reviews, stats
from . import guide
from .pages import terms_banner

TITLE = _('Home')
WELCOME = _('Welcome')
SEARCH_FROM = 9  # stations: from this many the chip is a list with a search field
CHIP_TEMPLATE = 'partners/admin/station_chip.html'


def partner_home(request, context):
    context.update(title=TITLE, ui_page=PageHeader(title=TITLE), dashboard_template='partners/admin/home.html',
                   terms_banner=terms_banner(request), guide_css=guide.CSS)
    if not access.is_station_owner(request):
        return context
    first_steps = None if request.GET else station_reviews.guide(access.owner_for(request))  # a link's period, station
    if first_steps is not None:
        # A new partner: "Welcome" and its stations' checklist instead of statistics with nothing in them yet.
        context.update(title=WELCOME, ui_page=PageHeader(title=WELCOME), checklist=guide.home_checklist(first_steps))
        return context
    context['all_checked'] = guide.all_checked_note(request)
    owned = stats.owned_stations(request)
    chosen = stats.chosen_station(request, owned)
    context['dashboard'] = board(request, PAGE, title=heading(owned, chosen),
                                 chips=[station_chip(request, owned, chosen)])
    return context


def heading(owned, chosen):
    """"All your stations (3)", or the one station's logo and name."""
    if chosen is None:
        # Translators: short; on a phone the title has ~160 px beside "+ Add" and "Edit".
        return _('All your stations (%(count)s)') % {'count': len(owned)}
    return format_html('<span class="inline-flex items-center gap-3">{}<span>{}</span></span>',
                       thumb(chosen.thumbnail_url, placeholder='wave'), chosen.title)


def station_chip(request, owned, chosen) -> dict:
    """The "Station" chip of the toolbar's row ({template, label, value, options}): all the stations, then each, with
    its logo; every option keeps the page's dates. From SEARCH_FROM stations it is a list with a search field (the
    theme's combo), which loads the page when one is picked (htmx, the dates in hx-vals)."""
    filters = DashboardFilters(request.GET, page=PAGE)
    every = pgettext_lazy('stations', 'All (%(count)s)') % {'count': len(owned)}
    options = [{'value': stats.ALL, 'label': every, 'picture': thumb('', placeholder='layers'),
                'query': filters.query(**{stats.STATION: ''}),
                'current': chosen is None}]
    options += [{'value': str(station.pk), 'label': station.title,
                 'picture': thumb(station.thumbnail_url, placeholder='wave'),
                 'query': filters.query(**{stats.STATION: str(station.pk)}), 'current': chosen == station}
                for station in owned]
    return {
        'template': CHIP_TEMPLATE, 'name': stats.STATION, 'label': _('Station'),
        'value': chosen.title if chosen else pgettext_lazy('stations', 'All'), 'options': options,
        'search': len(owned) >= SEARCH_FROM, 'url': reverse('admin:index'),
        'dates': json.dumps(filters.values),
    }
