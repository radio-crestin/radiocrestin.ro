"""Where a station owner's announcements appear, and how one looks (the user, 2026-12-19: "a short popup explaining
where the announcements will be displayed and how they will look like"): a dialog over Announcements, opened by
itself on the partner's first visit (`opens_by_itself`, once per partner: PartnerAccount.announcements_explained_at,
set when the explainer is first shown) and from the list's "Where do announcements appear?" any time after.

The previews copy how listeners see an announcement placed inside a station: on its page on radiocrestin.ro, the bell
by the player opens "Anunțuri ale postului" with a card per announcement (web Announcements/StationAnnouncements.tsx,
StaticCard.tsx); in the app, the bell in the player opens the same sheet (mobile widgets/station_announcements.dart,
announcement_card.dart). The partner's newest announcement fills them, else an example."""
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html
from django.utils.safestring import mark_safe
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.ui import containers
from superapp.apps.admin_portal.ui.pages import Action, Crumb
from superapp.apps.admin_portal.ui.views import UIPage
from superapp.apps.radio_crestin.models import AgreementKind, Announcement, Stations
from superapp.apps.radio_crestin.services import announcement_html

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


def sample(owner) -> dict:
    """What the previews show: the owner's newest announcement, else an example; and its first station's name."""
    stations = list(Stations.objects.filter(owner=owner, disabled=False).order_by(*station_reviews.ORDER)[:1]) \
        if owner is not None else []
    station = stations[0].title if stations else 'Radio Exemplu'
    newest = (Announcement.objects.filter(owner=owner).order_by('-starts_at', '-pk').first()
              if owner is not None else None)
    if newest is not None and newest.title:
        return {'station': station, 'title': newest.title, 'button': newest.action_label,
                'body': mark_safe(announcement_html.body_html(newest.body_markdown))}  # sanitized: b, i, a, br
    return {'station': station, 'title': gettext('Christmas concert, live'),
            'body': format_html(gettext('Join us on {} for carols sung live in the studio.'),
                                format_html('<strong>{}</strong>', gettext('Sunday at 18:00'))),
            'button': gettext('Details')}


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
        return {**super().get_context_data(**kwargs), 'sample': sample(self.agreement.owner if self.agreement else None),
                'guide_css': CSS,
                'list_url': reverse('admin:partners_partnerannouncement_changelist')}
