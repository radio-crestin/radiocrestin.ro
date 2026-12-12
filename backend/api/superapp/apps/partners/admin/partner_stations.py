"""A station owner's "My stations": its stations as listeners see them, each with its details, the way to change them
(an answer staff review: views/stations.py) and to ask for its removal; "Add a station" asks us to add one.

A row opens the station's page (the user: "you will open the station from …/partnerstation/<id>/change/ and in the
table the station needs a review"), its review open while the station waits for it (`?review=1`, ReviewFirst;
views/station_review.py); its columns, tabs and filters are PartnerStationList's. On the page, the review comes first,
right under the header (its progress across the owner's stations; get_ui_next_step). The page's "Change
details" opens the edit form in the right drawer (`<change url>?_edit=1`, data-ui-drawer); saving closes it. The
form's widgets (logo, stream check, WhatsApp) need their script on the page before Alpine starts and the stream
check's wider policy, so the list and the record page carry both. The old `<id>/details/` address opens the list
with the drawer open. The page's right column holds the station's numbers (`<id>/stats/`, views/station_stats.py,
loaded after the page; on a phone they come under the header); they hold its listeners now, so the strip under the
header keeps the song playing."""
from django import forms
from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.template.loader import render_to_string
from django.shortcuts import get_object_or_404, redirect
from django.urls import path, reverse
from django.utils.http import urlencode
from django.utils.formats import date_format
from django.utils.html import format_html
from django.utils.timezone import localtime
from django.utils.translation import gettext_lazy as _, ngettext

from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.ui import containers
from superapp.apps.admin_portal.ui.containers import DRAWER_VAR, EDIT_VAR
from superapp.apps.admin_portal.ui.pages import Action, DetailCard, DetailRow, NextStep
from superapp.apps.admin_portal.ui.record_actions import ObjectAction
from superapp.apps.radio_crestin.admin.station_sections import PartnerStationPage
from superapp.apps.radio_crestin.services import agreement_artwork
from superapp.apps.radio_crestin.widgets import allow_stream_checks
from superapp.apps.radio_crestin.widgets.media import WIDGET_MEDIA

from ..access import account_for, owner_for
from ..forms import STATION_SECTIONS
from ..models import PartnerStation
from ..partner_admin import PartnerModelAdmin
from ..services import answers, station_reviews, station_summary
from ..views.pages import terms_banner
from ..views.station_review import REVIEW_VAR, StationReviewPage, review_groups, review_url
from ..views.station_stats import station_stats, stats_url
from ..views.stations import (
    StationEditPage, StationLogoPage, StationRemovePage, StationSectionPage, can_ask_to_remove,
)
from .partner_station_list import PartnerStationList

SHOWN, HIDDEN, LEAVING = 'shown', 'hidden', 'leaving'
SHOWN_WORDS = {SHOWN: _('In the apps'), HIDDEN: _('Not shown yet'), LEAVING: _('Removal requested')}


@admin.register(PartnerStation, site=superapp_admin_site)
class PartnerStationAdmin(PartnerStationList, PartnerStationPage, PartnerModelAdmin):
    partner_kind = 'station'
    ui_boost = False  # the list loads fully: the drawer's widgets need their script in the page's head
    ui_empty_text = _("You have no active stations on Radio Creștin. Select “Add a station” to get started.")
    ui_row_menu = False
    fields = ('title', 'stream_url', 'website', 'facebook_page_id', 'email', 'phone', 'whatsapp', 'description')
    ui_details = ('stream_url', 'website')
    PERIOD = 'days'  # the station page's ?days=: the numbers' period (views/station_stats.py)
    ui_next_step_first = True  # the review (or what waits) right under the header, before the song playing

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
            path('<path:object_id>/details/', self.admin_site.admin_view(self.old_details_link),
                 name='partners_partnerstation_details'),
            page(StationRemovePage, '<path:object_id>/remove/', 'remove'),
            page(StationReviewPage, '<path:object_id>/confirm/', 'confirm'),
            page(StationLogoPage, '<path:object_id>/new-logo/', 'logo'),
            path('<path:object_id>/section/<str:section>/', self.admin_site.admin_view(self.section_view),
                 name='partners_partnerstation_section'),
            path('<path:object_id>/stats/', self.admin_site.admin_view(self.stats_view),
                 name='partners_partnerstation_stats'),
        ] + super().get_urls()

    @property
    def media(self):
        return super().media + WIDGET_MEDIA + forms.Media(css={'all': ['partners/station_review.css']})

    def get_changelist(self, request, **kwargs):
        return type('PartnerStationChangeList', (ReviewFirst, super().get_changelist(request, **kwargs)), {})

    def changelist_view(self, request, extra_context=None):
        return allow_stream_checks(super().changelist_view(request, extra_context))

    def change_view(self, request, object_id, form_url='', extra_context=None):
        if EDIT_VAR in request.GET:
            return self.edit_view(request, object_id)
        return allow_stream_checks(super().change_view(request, object_id, form_url, extra_context))

    def edit_view(self, request, object_id):
        return allow_stream_checks(StationEditPage.as_view(model_admin=self)(request, object_id=object_id))

    def section_view(self, request, object_id, section):
        return allow_stream_checks(StationSectionPage.as_view(model_admin=self)(request, object_id=object_id,
                                                                                 section=section))

    def stats_view(self, request, object_id):
        """The numbers at the top of the station's page; another partner's station is a 404."""
        if not self.has_view_permission(request):
            raise PermissionDenied
        station = get_object_or_404(self.get_queryset(request), pk=object_id)
        return station_stats(request, station, station_summary.period_days(request.GET.get(self.PERIOD)))

    def old_details_link(self, request, object_id):
        """Before 2026-12-11 the form was a page of its own: its address opens the list with the drawer open (a form
        posted from that page still saves). Another partner's station is a 404, as everywhere."""
        if request.method == 'POST':
            return self.edit_view(request, object_id)
        station = get_object_or_404(self.get_queryset(request), pk=object_id)
        changelist = reverse('admin:partners_partnerstation_changelist')
        return redirect(f'{changelist}?{urlencode({DRAWER_VAR: edit_url(station.pk)})}')

    # The list ---------------------------------------------------------------------------------------------------

    def get_ui_summary(self, request, cl=None):
        return _("These details appear on the website and in the apps. We review changes before publishing them.")

    def get_ui_actions(self, request):
        if account_for(request) is None:
            return []
        return [Action(_('Add a station'), href=reverse('admin:partners_new_station'), icon='plus')]

    def get_ui_callout(self, request):
        banner = terms_banner(request)
        if banner is not None:
            version = banner['version']
            return {'tone': 'warn', 'icon': 'policy', 'heading': _('New terms: %(title)s') % {'title': version.title},
                    'text': format_html('{} {}', version.summary or _('They apply from %(day)s.') % {
                        'day': date_format(localtime(version.effective_at), 'DATE_FORMAT')},
                        render_to_string('partners/admin/how_to_leave.html', {'day': version.effective_at})),
                    'action': Action(_('Read and accept'), href=reverse('admin:partners_terms'))}
        account = account_for(request)
        if account is not None and account.agreement.to_review:
            return {'tone': 'info', 'icon': 'clock', 'heading': _('Changes in review'),
                    'text': _("We are checking the changes you sent. Until then, the website and the apps show "
                              "the details below.")}
        return None

    def station_notes(self, obj):
        state = self._state(obj)
        shown = [] if state == SHOWN else [({HIDDEN: 'neutral', LEAVING: 'warn'}[state], SHOWN_WORDS[state])]
        return shown + super().station_notes(obj)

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
        return edit_url(obj.pk)  # the drawer, as "Change details"

    def partner_section_url(self, request, obj, key):
        """"Public details" and "Listening": their pencils open only their fields, in a dialog."""
        if key not in STATION_SECTIONS:
            return ''
        return reverse('admin:partners_partnerstation_section', args=(obj.pk, key))

    def partner_section_rows(self, request, obj, key):
        from ..forms import StationForm

        return len(STATION_SECTIONS[key]) if key in STATION_SECTIONS else len(StationForm.base_fields)

    def partner_reviews_url(self, request, obj):
        return f"{reverse('admin:partners_partnerreview_changelist')}?station={obj.pk}"

    def ui_record_context(self, request, obj, context):
        """The sections without "Statistics": the numbers are in the right column."""
        found = super().ui_record_context(request, obj, context)
        found['ui_station_sections'] = [section for section in found['ui_station_sections']
                                        if section.key != 'statistics']
        return found

    def get_ui_cards(self, request, obj):
        """The station's numbers in the right column, loaded after the page (the period its ?days= names)."""
        url = stats_url(obj.pk, station_summary.period_days(request.GET.get(self.PERIOD)))
        card = render_to_string('partners/admin/station_stats_lazy.html', {'url': url}, request=request)
        return [*super().get_ui_cards(request, obj), DetailCard(card, aside=True)]

    def get_ui_key_facts(self, request, obj):
        """The song playing and since when: the listeners now open the numbers below."""
        return [fact for fact in super().get_ui_key_facts(request, obj) if str(fact.label) != str(_('Listeners now'))]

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
            return NextStep(_('Removal requested'), _("We’ll review your request within 7 days. Saving the station "
                                                      "details again cancels the request."), tone='warn')
        if station_reviews.is_pending(obj):
            # Until the owner saves its details or confirms them (services/station_reviews.py).
            return self.review_step(request, obj)
        if agreement.to_review:
            return NextStep(_('Changes in review'), _('We are checking the changes you sent. Until then, listeners '
                                                      'see the details below.'), tone='info')
        return None

    def review_step(self, request, obj):
        """"Check this station": the review's dialog, open at once from `?review=1`; with several stations, how many
        the owner checked ("2 of 5 stations checked")."""
        attrs = containers.opens('dialog', 'md', rows=sum(len(group.rows) for group in review_groups(obj)))
        if request.GET.get(REVIEW_VAR):
            attrs['data-ui-open-now'] = REVIEW_VAR
        review = Action(_('Check the details'), href=review_url(obj.pk), icon='checklist', variant='primary',
                        attrs=attrs)
        checked, total = station_reviews.progress(obj.owner)
        several = total > 1
        progress = ngettext('%(checked)d of %(count)d station checked', '%(checked)d of %(count)d stations checked',
                            total) % {'checked': checked, 'count': total} if several else ''
        return NextStep(_('Check this station'), _("Check what listeners see, then confirm the details or change "
                                                   "what is out of date."), action=review, tone='brand',
                        progress=progress, percent=100 * checked / total if several else None)

    def get_object_actions(self, request, obj):
        actions = [ObjectAction(_('Change details'), edit_url(obj.pk), kind='primary', icon='edit', container='drawer',
                                attrs={'data-ui-rows': str(self.partner_section_rows(request, obj, ''))})]
        if can_ask_to_remove(self._agreement(obj), obj):
            actions.append(ObjectAction(_("Request removal"), reverse('admin:partners_partnerstation_remove',
                                                                    args=(obj.pk,)), kind='danger',
                                        container='dialog', size='sm', group=_('Removal')))
        return actions


class ReviewFirst:
    """My stations' rows: a station that waits for the owner's review opens with its review (`?review=1`); the
    others open their page."""

    def url_for_result(self, result):
        url = super().url_for_result(result)
        return url if getattr(result, 'guided', True) else f'{url}?{REVIEW_VAR}=1'


def edit_url(station_id) -> str:
    """The station's edit form: in the drawer from a link with data-ui-drawer, a page without JavaScript."""
    return f"{reverse('admin:partners_partnerstation_change', args=(station_id,))}?{EDIT_VAR}=1"
