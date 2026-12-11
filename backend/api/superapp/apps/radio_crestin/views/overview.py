"""The admin's home page (/portal/) is Radio Creștin's Overview: the person's dashboard of widgets (overview_widgets.py; "+ Add",
"Edit", kept per person), each loading as its own cached fragment. Unfold's DASHBOARD_CALLBACK (superapp/settings.py)
calls `dashboard_callback` for the admin's index, whose template (admin_portal's ui/portal/index.html) then draws
radio_crestin/overview.html instead of the list of apps."""

from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.ui.dashboard.views import board
from superapp.apps.admin_portal.ui.pages import PageHeader

from ..overview_widgets import PAGE

TITLE = _('Overview')


def dashboard_callback(request, context):
    context.update(
        title=TITLE,
        ui_page=PageHeader(title=TITLE),  # the page draws its own header: no legacy title row (admin/base.html)
        dashboard=board(request, PAGE, title=TITLE),
        dashboard_template='radio_crestin/overview.html',
    )
    return context
