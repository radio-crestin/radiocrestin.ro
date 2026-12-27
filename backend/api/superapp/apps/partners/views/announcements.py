"""Where a station owner's announcements appear, and how one looks (the user, 2026-12-19: "a short popup explaining
where the announcements will be displayed and how they will look like"): a dialog over Announcements, opened by
itself on the partner's first visit (`opens_by_itself`, once per partner: PartnerAccount.announcements_explained_at,
set when the explainer is first shown) and from the list's "Where do announcements appear?" any time after.

It says in one line that an announcement shows on the website and in the app, and below it shows one as a station
would post it (its WhatsApp group: programme, contests, prayer requests) in the card radiocrestin.ro draws (static
partners/announcement-card.webp: a real screenshot of a partner's own announcement, sent with this form's fields and
approved, alone on its station's page, 520 px wide in light mode). A partner sets no icon and no category, so the card
has the website's default "i" tile and no label. The user, 2026-12-19: "display only the notification
section and explain that it will appear on the website and in the app"; "adapt the displayed message to what a
station would like to advertise, display it below the description". On a station's page that station's own
announcements take the card first (web utils/announcements.ts `stationFirst`); the app shows them in the player's
sheet."""
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.ui import containers
from superapp.apps.admin_portal.ui.pages import Action, Crumb
from superapp.apps.admin_portal.ui.views import UIPage
from superapp.apps.radio_crestin.models import AgreementKind, Stations

from ..models import PartnerAccount
from ..partner_admin import partner_view
from ..services import station_reviews
from .guide import CSS
from .pages import PartnerPageMixin

TEMPLATE = 'partners/admin/announcements_explained.html'  # the page
DIALOG = 'partners/admin/announcements_explained_dialog.html'


def explainer_url() -> str:
    return reverse('admin:partners_announcements_explained')


def opens_by_itself(account) -> bool:
    return account is not None and account.announcements_explained_at is None


def explainer_action(account) -> Action:
    """The list's button; on the first visit it opens as the page loads (containers.js data-ui-open-now)."""
    attrs = containers.opens('dialog', 'md')
    if opens_by_itself(account):
        attrs['data-ui-open-now'] = ''
    return Action(_('Where do announcements appear?'), href=explainer_url(), icon='info', attrs=attrs)


def mark_explained(account):
    if opens_by_itself(account):
        account.announcements_explained_at = timezone.now()
        PartnerAccount.objects.filter(pk=account.pk, announcements_explained_at__isnull=True).update(
            announcements_explained_at=account.announcements_explained_at)


SCREENSHOT = 'partners/announcement-card.webp'  # 1012 × 340


def station_name(owner) -> str:
    """The owner's first station, as the explainer names it ("on Radio Exemplu's page")."""
    station = (Stations.objects.filter(owner=owner, disabled=False).order_by(*station_reviews.ORDER).first()
               if owner is not None else None)
    return station.title if station else 'Radio Exemplu'


@partner_view
class AnnouncementsExplainedPage(PartnerPageMixin, UIPage):
    """In the dialog over Announcements (its body: ui/containers/frame.html); opened directly, a page."""

    title = _('Where your announcements appear')
    template_name = TEMPLATE
    kind = AgreementKind.STATION

    def get_template_names(self):
        return [DIALOG] if containers.container_of(self.request) else [TEMPLATE]

    def get_breadcrumbs(self):
        return [Crumb(_('Announcements'), reverse('admin:partners_partnerannouncement_changelist'))]

    def get_context_data(self, **kwargs):
        mark_explained(self.account)
        return {**super().get_context_data(**kwargs),
                'station': station_name(self.agreement.owner if self.agreement else None),
                'screenshot': SCREENSHOT, 'guide_css': CSS,
                'list_url': reverse('admin:partners_partnerannouncement_changelist')}
