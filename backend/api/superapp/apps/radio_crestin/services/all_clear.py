"""A list widget's good news (overview_widgets.py, partners dashboard_widgets.py): when it has nothing to list because
all is well (no outage, no message waiting, no station needing attention), what is true instead, drawn with a check
(templates/radio_crestin/overview/_all_clear.html), not the faded placeholder of a widget that has no data."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import ClassVar

from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import ngettext

from superapp.apps.admin_portal.ui.table import short_text


@dataclass(frozen=True)
class AllClear:
    title: str
    text: str = ''

    all_clear: ClassVar[bool] = True  # what the list templates ask


def no_outages(stations: int, measured_since: datetime | None) -> AllClear:
    """No station went down in the window: since the log began, when that is inside it."""
    if measured_since is not None:
        title = _('No outages since %(day)s') % {'day': short_text(timezone.localtime(measured_since).date())}
    else:
        title = _('No outages in this period')
    text = ngettext('The station stayed on air.', 'All %(count)d stations stayed on air.', stations) % {
        'count': stations}
    return AllClear(title, text)
