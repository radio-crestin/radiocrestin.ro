"""A partner's home in the admin (/portal/; radio_crestin/views/overview.py hands it partners): a station owner's
dashboard (dashboard_widgets.py) for all its stations, or for the one the URL names (`?station=<id>`; another's
station is a 404), picked with the "Station" chip in the toolbar's row; a music producer's has no numbers yet. A new
terms version waiting for the partner's answer shows above it (views/pages.py terms_banner), and a station owner's
stations that still wait for its review (services/station_reviews.py: "Complete your stations' details", to the
station, or to My stations' "To check" tab)."""
import json

from django.urls import reverse
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _
from django.utils.translation import ngettext
from django.utils.translation import pgettext_lazy

from superapp.apps.admin_portal.ui.dashboard.filters import DashboardFilters
from superapp.apps.admin_portal.ui.dashboard.views import board
from superapp.apps.admin_portal.ui.pages import PageHeader
from superapp.apps.radio_crestin.admin.picture_cells import thumb

from .. import access
from ..dashboard_widgets import PAGE
from ..services import station_reviews, stats
from .pages import terms_banner
from .station_review import review_page_url

TITLE = _('Home')
SEARCH_FROM = 9  # stations: from this many the chip is a list with a search field
CHIP_TEMPLATE = 'partners/admin/station_chip.html'


def partner_home(request, context):
    context.update(title=TITLE, ui_page=PageHeader(title=TITLE), dashboard_template='partners/admin/home.html',
                   terms_banner=terms_banner(request))
    if not access.is_station_owner(request):
        return context
    context['stations_guide'] = stations_guide(request)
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


def stations_guide(request) -> dict | None:
    """Its stations waiting for the owner's review, until none is ({text, url}): one is named and opens its page with
    its review; several open My stations' "To check" tab (each row there opens its review)."""
    owner = access.owner_for(request)
    left = station_reviews.count(owner)
    if not left:
        return None
    if left == 1:
        station = station_reviews.pending(owner)[0]
        return {'url': review_page_url(station.pk),
                'text': _('The station %(title)s is waiting for your review: check what listeners see.') % {
                    'title': station.title}}
    total = owner.stations.filter(disabled=False).count()
    if left >= total:
        text = ngettext('Your %(count)d station is waiting for your review: check what listeners see.',
                        'All %(count)d of your stations are waiting for your review: check what listeners see of each.',
                        total) % {'count': total}
    else:
        text = ngettext('%(left)d of your %(count)d station is waiting for your review: check what listeners see.',
                        '%(left)d of your %(count)d stations are waiting for your review: check what listeners see '
                        'of each.', total) % {'left': left, 'count': total}
    return {'url': f"{reverse('admin:partners_partnerstation_changelist')}?view=to_check", 'text': text}

