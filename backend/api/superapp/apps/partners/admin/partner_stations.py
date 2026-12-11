"""A station owner's "My stations": its stations as listeners see them, each with its details, the way to change them
(an answer staff review: views/stations.py) and to ask for its removal; "Add a station" asks us to add one."""
import unfold.decorators
from django.contrib import admin
from django.urls import path, reverse
from django.utils.formats import date_format
from django.utils.timezone import localtime
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.ui.pages import Action, DetailRow, NextStep
from superapp.apps.admin_portal.ui.record_actions import ObjectAction
from superapp.apps.radio_crestin.admin import station_display as show
from superapp.apps.radio_crestin.admin.station_sections import PartnerStationPage
from superapp.apps.radio_crestin.services import agreement_artwork

from ..access import account_for, owner_for
from ..models import PartnerStation
from ..partner_admin import PartnerModelAdmin
from ..services import answers
from ..views.pages import terms_banner
from ..views.stations import StationEditPage, StationLogoPage, StationRemovePage, can_ask_to_remove

SHOWN, HIDDEN, LEAVING = 'shown', 'hidden', 'leaving'
SHOWN_LABELS = {SHOWN: 'success', HIDDEN: '', LEAVING: 'warning'}
SHOWN_WORDS = {SHOWN: _('In the apps'), HIDDEN: _('Not shown yet'), LEAVING: _('Removal requested')}


@admin.register(PartnerStation, site=superapp_admin_site)
class PartnerStationAdmin(PartnerStationPage, PartnerModelAdmin):
    partner_kind = 'station'
    list_display = ('station_cell', 'shown_badge', 'website')
    search_fields = ('title',)
    ui_empty_text = _("You have no active stations in Radio Creștin. Add one with \"Add a station\".")
    ui_row_menu = False
    fields = ('title', 'stream_url', 'website', 'facebook_page_id', 'email', 'phone', 'whatsapp', 'description')
    ui_details = ('stream_url', 'website')

    def partner_queryset(self, request, queryset):
        owner = owner_for(request)
        if owner is None:
            return queryset.none()
        return queryset.filter(owner=owner, disabled=False).select_related(
            'owner__agreement__latest_answer', 'latest_station_uptime', 'latest_station_now_playing__song__artist',
        ).prefetch_related('owner__agreement__latest_answer__stations')

    def get_urls(self):
        def page(view, route, name):
            return path(route, self.admin_site.admin_view(view.as_view(model_admin=self)),
                        name=f'partners_partnerstation_{name}')

        return [
            page(StationEditPage, '<path:object_id>/details/', 'details'),
            page(StationRemovePage, '<path:object_id>/remove/', 'remove'),
            page(StationLogoPage, '<path:object_id>/new-logo/', 'logo'),
        ] + super().get_urls()

    # The list ---------------------------------------------------------------------------------------------------

    def get_ui_summary(self, request, cl=None):
        return _('What listeners see on the website and in the apps. We check changes before they show.')

    def get_ui_actions(self, request):
        if account_for(request) is None:
            return []
        return [Action(_('Add a station'), href=reverse('admin:partners_new_station'), icon='plus'),
                Action(_('Public contacts'), href=reverse('admin:partners_contacts'), icon='contacts')]

    def get_ui_callout(self, request):
        banner = terms_banner(request)
        if banner is not None:
            version = banner['version']
            return {'tone': 'warn', 'icon': 'policy', 'heading': _('New terms: %(title)s') % {'title': version.title},
                    'text': version.summary or _('They apply from %(day)s unless you reject them.') % {
                        'day': date_format(localtime(version.effective_at), 'DATE_FORMAT')},
                    'action': Action(_('Read and accept'), href=reverse('admin:partners_terms'))}
        account = account_for(request)
        if account is not None and account.agreement.to_review:
            return {'tone': 'info', 'icon': 'clock', 'heading': _('Changes in review'),
                    'text': _("We are checking the changes you sent. Until then, the website and the apps show "
                              "the details below.")}
        return None

    @unfold.decorators.display(description=_('Station'), ordering='title')
    def station_cell(self, obj):
        return show.station_named(obj)

    @unfold.decorators.display(description=_('Status'), label=SHOWN_LABELS)
    def shown_badge(self, obj):
        state = self._state(obj)
        return state, SHOWN_WORDS[state]

    @staticmethod
    def _agreement(obj):
        """The station's agreement: its owner's (the queryset fetched it, with the latest answer's stations)."""
        return obj.owner.agreement

    def _state(self, obj):
        if answers.pending_removal(self._agreement(obj), obj):
            return LEAVING
        return SHOWN if obj.platforms else HIDDEN

    # The record page --------------------------------------------------------------------------------------------

    def partner_edit_url(self, request, obj):
        return reverse('admin:partners_partnerstation_details', args=(obj.pk,))

    def partner_reviews_url(self, request, obj):
        return f"{reverse('admin:partners_partnerreview_changelist')}?station={obj.pk}"

    def partner_stats_url(self, request, obj):
        return f"{reverse('admin:index')}?station={obj.pk}"

    def get_ui_detail_badges(self, request, obj):
        state = self._state(obj)
        badges = [({SHOWN: 'ok', HIDDEN: 'neutral', LEAVING: 'warn'}[state], SHOWN_WORDS[state])]
        agreement = self._agreement(obj)
        if agreement.to_review and agreement_artwork.pending_station(agreement, obj):
            badges.append(('info', _('New logo in review')))
        return badges

    def get_ui_detail_facts(self, request, obj):
        return [DetailRow(_('Website'), obj.website, href=obj.website)] if obj.website else []

    def get_ui_next_step(self, request, obj):
        agreement = self._agreement(obj)
        if answers.pending_removal(agreement, obj):
            return NextStep(_('Removal requested'), _('We check the request within 7 days. Saving its details again '
                                                      'cancels it.'), tone='warn')
        if agreement.to_review:
            return NextStep(_('Changes in review'), _('We are checking the changes you sent. Until then, listeners '
                                                      'see the details below.'), tone='info')
        return None

    def get_object_actions(self, request, obj):
        actions = [ObjectAction(_('Change details'), reverse('admin:partners_partnerstation_details',
                                                             args=(obj.pk,)), kind='primary', icon='edit')]
        if can_ask_to_remove(self._agreement(obj), obj):
            actions.append(ObjectAction(_('Ask to remove'), reverse('admin:partners_partnerstation_remove',
                                                                    args=(obj.pk,)), kind='danger',
                                        container='dialog', size='sm', group=_('Removal')))
        return actions
