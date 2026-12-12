"""The admin's home page (/portal/) is Radio Creștin's Overview: the person's dashboard of widgets (overview_widgets.py; "+ Add",
"Edit", kept per person), each loading as its own cached fragment. Unfold's DASHBOARD_CALLBACK (superapp/settings.py)
calls `dashboard_callback` for the admin's index, whose template (admin_portal's ui/portal/index.html) then draws
radio_crestin/overview.html instead of the list of apps. A partner gets its own home instead (partners/views/home.py)."""

from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.ui.dashboard.views import board
from superapp.apps.admin_portal.ui.pages import PageHeader

from ..overview_widgets import PAGE

TITLE = _('Overview')


def dashboard_callback(request, context):
    from superapp.apps.partners.access import is_partner_request  # noqa: PLC0415 - partners imports radio_crestin

    if is_partner_request(request):  # a partner's own home: its stations' numbers, never the staff Overview
        from superapp.apps.partners.views.home import partner_home  # noqa: PLC0415

        return partner_home(request, context)
    context.update(
        title=TITLE,
        ui_page=PageHeader(title=TITLE),  # the page draws its own header: no legacy title row (admin/base.html)
        dashboard=board(request, PAGE, title=TITLE),
        dashboard_template='radio_crestin/overview.html',
    )
    return context
