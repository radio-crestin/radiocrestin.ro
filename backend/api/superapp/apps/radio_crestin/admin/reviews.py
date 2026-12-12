"""Reviews: listeners' stars (and a message) for a station or one of its songs, and the station's public reply (its
owner writes it in the partner portal). The list answers what people say (with a message), the low ratings to look
at, the unverified ones, and which reviews the stations answered. A review's page is the same conversation its
station's owner sees (review_page.py): the message in a card, the reply in a band under it (read only), and a rail
with the newer and older review, the station's rating, the listener's other reviews, then staff's own fields: who
wrote the reply and whether it was emailed, the reviewer's IP, device, login and email, verified, the dates. Staff
can hide the reply (or show it again). The reviewer's optional email is private: only on the record page, for people
who may change reviews, and never exported."""
import unfold.decorators
from django.contrib import admin
from django.db.models import Q
from django.http import HttpResponseNotAllowed
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils.formats import date_format
from django.utils.html import format_html
from django.utils.http import urlencode
from django.utils.timezone import localtime
from django.utils.translation import gettext_lazy as _
from import_export.resources import ModelResource
from unfold.contrib.filters.admin import AutocompleteSelectFilter
from unfold.decorators import display

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.ui.pages import DetailRow, QuickFilter
from superapp.apps.admin_portal.ui.record_actions import ObjectAction
from superapp.apps.admin_portal.utils.post_actions import shows_own_page

from ..models import Reviews
from ..services import review_replies
from . import confirm, review_page

MAX_STARS = 5
VERIFIED_LABELS = {True: 'success', False: ''}
REPLIED = ~Q(station_reply='')
REPLY_SECTION = _('Station reply')
REVIEWER_SECTION = _('Reviewer')


def stars_text(stars):
    """★★★☆☆ and the number, for people and for screen readers ("3 of 5")."""
    if stars is None:
        return '-'
    return format_html('<span aria-hidden="true">{}{}</span> <span class="text-text-3">{}</span>',
                       '★' * stars, '☆' * (MAX_STARS - stars),
                       _('%(stars)s of %(max)s') % {'stars': stars, 'max': MAX_STARS})


def when(moment, with_time=True):
    return date_format(localtime(moment), 'j M Y, H:i' if with_time else 'j M Y') if moment else ''


class ReviewResource(ModelResource):
    """Exports and imports: every field but the reviewer's private email."""

    class Meta:
        model = Reviews
        # Never the reviewer's address, IP or device id (the device id guards who may change the address).
        exclude = ('email', 'ip_address', 'user_identifier')


def review_tab_title(review) -> dict:
    """The browser tab of a review's page, staff's and the station owner's: "Review of <station> | Reviews | <site>"
    (Django's would say "View review" and the review's name, with its IP)."""
    return {'title': _('Reviews'), 'subtitle': _('Review of %(station)s') % {'station': review.station.title}}


@admin.register(Reviews, site=superapp_admin_site)
class ReviewsAdmin(SuperAppModelAdmin):
    resource_classes = [ReviewResource]
    ui_import = False  # export only: reviews are written by listeners, never imported
    list_display = ['stars_display', 'message_preview', 'verified_status', 'reply_state', 'station', 'song',
                    'user_identifier', 'created_at', 'ip_address']
    ui_primary_column = 'message_preview'  # the message takes the width, not the stars
    # Until a person chooses them (Table settings): the table fits 1280 px, its primary column 10rem or wider.
    default_hidden_columns = ('ip_address', 'user_identifier', 'song')
    list_filter = [
        'stars',
        'verified',
        'created_at',
        ('station', AutocompleteSelectFilter),
        ('song', AutocompleteSelectFilter),
    ]
    list_select_related = ['station', 'song__artist']
    search_fields = ['ip_address', 'user_identifier', 'station__title', 'message', 'user__email',
                     'user__anonymous_id', 'song__name']
    autocomplete_fields = ['user', 'station', 'song']
    readonly_fields = ['created_at', 'updated_at', 'stars_display', 'ip_address', 'reply_written', 'reply_visibility',
                       'reply_emailed']
    ordering = ['-created_at']
    actions = ['verify_reviews', 'unverify_reviews']
    actions_detail = ['hide_station_reply', 'show_station_reply']
    # The page draws the review itself (the card: review_page.py), so its fieldset is the edit form's only; the
    # reply's facts, the reviewer and the status are in the rail.
    fieldsets = (
        (_('Review'), {'fields': ('station', 'song', 'stars', 'message'), 'classes': ('ui-form-only',)}),
        (REPLY_SECTION, {'fields': ('reply_written', 'reply_visibility', 'reply_emailed'), 'classes': ('ui-aside',)}),
        (REVIEWER_SECTION, {'fields': ('ip_address', 'user_identifier', 'user'), 'classes': ('ui-aside',)}),
        (_('Status'), {'fields': ('verified',), 'classes': ('ui-aside',)}),
        (_('Timestamps'), {'fields': ('created_at', 'updated_at'), 'classes': ('ui-form-only', 'collapse')}),
    )
    ui_status_column = 'verified_status'
    ui_quick_filters = (
        QuickFilter('with-message', _('With a message'), q=Q(message__isnull=False) & ~Q(message='')),
        QuickFilter('low', _('1–2 stars'), q=Q(stars__lte=2)),
        QuickFilter('high', _('4–5 stars'), q=Q(stars__gte=4)),
        QuickFilter('replied', _('Replied'), q=REPLIED),
        QuickFilter('not-replied', _('Not replied'), q=Q(station_reply='')),
        QuickFilter('reply-hidden', _('Reply hidden'), q=REPLIED & Q(station_reply_hidden_at__isnull=False),
                    more=True),
        QuickFilter('unverified', _('Unverified'), q=Q(verified=False), more=True),
    )
    ui_empty_text = _('Reviews appear here when listeners rate a station or a song.')

    class Media:
        css = {'all': (review_page.CSS,)}

    def has_add_permission(self, request):
        return False  # listeners write reviews from the apps and the website: staff never make one up

    def get_ui_search_placeholder(self, request):
        return _('Search by message, station or song')

    def get_fieldsets(self, request, obj=None):
        """The reviewer's email only for people who may change the review (and so remove it when asked)."""
        fieldsets = super().get_fieldsets(request, obj)
        if not self.has_change_permission(request, obj):
            return fieldsets
        return tuple(
            (title, {**options, 'fields': (*options['fields'], 'email')}) if title == REVIEWER_SECTION else (title, options)
            for title, options in fieldsets
        )

    @display(description=_('Rating'), ordering='stars')
    def stars_display(self, obj):
        return stars_text(obj.stars)

    @display(description=_('Message'))
    def message_preview(self, obj):
        if not obj.message:
            return format_html('<span class="text-text-3">{}</span>', _('No message'))
        return obj.message  # whole: the table's primary column wraps it to 2 lines, the rest in the cell's title

    @display(description=_('Status'), ordering='verified', label=VERIFIED_LABELS)
    def verified_status(self, obj):
        return obj.verified, _('Verified') if obj.verified else _('Unverified')

    @display(description=_('Station reply'), ordering='station_reply_at')
    def reply_state(self, obj):
        if not obj.station_reply:
            return format_html('<span class="text-text-3">{}</span>', '—')
        return _('Reply hidden') if obj.station_reply_hidden_at else _('Replied')

    # ------------------------------------------------------------ the reply's rows (read-only: the owner writes it)

    @display(description=_('Written'))
    def reply_written(self, obj):
        if not obj.station_reply:
            return self.get_empty_value_display()  # None would show as "None"
        by = obj.station_reply_by.email if obj.station_reply_by_id else _('a deleted login')
        return _('By %(by)s, %(when)s') % {'by': by, 'when': when(obj.station_reply_at)}

    @display(description=_('Visibility'))
    def reply_visibility(self, obj):
        if not obj.station_reply:
            return self.get_empty_value_display()  # None would show as "None"
        if obj.station_reply_hidden_at:
            return _('Hidden by staff since %(when)s') % {'when': when(obj.station_reply_hidden_at, with_time=False)}
        return _('Shown under the review on the website and in the apps')

    @display(description=_('Emailed to the reviewer'))
    def reply_emailed(self, obj):
        if not obj.station_reply:
            return self.get_empty_value_display()  # None would show as "None"
        if not obj.email:
            return _('No: the reviewer left no email')
        if obj.station_reply_emailed_at:
            return when(obj.station_reply_emailed_at)
        return _('Not yet')

    # ------------------------------------------------------------ record page

    def ui_record_context(self, request, obj, context):
        """The conversation (review_page.py) as the page's content, the card in the main column; the rail starts with
        where to go next and the station, then staff's own fields (the theme's "Details" and the rail fieldsets)."""
        found = super().ui_record_context(request, obj, context)
        cards = found.get('ui_cards') or {}
        rail = self.rail_html(request, obj, details=found.get('ui_details_rows') or [],
                              details_edit=found.get('ui_details_edit') or '', modules=found.get('ui_rail_modules') or [])
        found.update(ui_details_rows=[], ui_rail_modules=[], **review_tab_title(obj), ui_cards={
            **cards, 'before': cards.get('before') or {}, 'end': [self.card_html(request, obj), *(cards.get('end') or [])],
            'aside': [rail, *(cards.get('aside') or [])],
        })
        return found

    def card_html(self, request, review):
        hidden = _('Hidden by staff since %(when)s') % {'when': when(review.station_reply_hidden_at, with_time=False)} \
            if review.station_reply_hidden_at else ''
        return review_page.card_html(request, review, 'admin/radio_crestin/reviews/station_reply.html',
                                     {'hidden_text': hidden})

    def rail_html(self, request, review, details, details_edit, modules):
        everyone = self.get_queryset(request)
        newer, older = review_page.neighbours(everyone, review)
        numbers = review_page.station_numbers(everyone, review.station)
        changelist = reverse('admin:radio_crestin_reviews_changelist')

        def page(found):
            url = reverse('admin:radio_crestin_reviews_change', args=(found.pk,)) if found else ''
            return review_page.keeping_list(url, request) if found else ''

        listener = (review.user.email or review.user.anonymous_id) if review.user_id else review.user_identifier
        return review_page.rail_html(
            request, newer_url=page(newer), older_url=page(older),
            back_url=review_page.back_to_list(changelist, request), station=review.station,
            station_count=numbers['count'], station_average=numbers['average'],
            station_reviews_url=f'{changelist}?{urlencode({"station__id__exact": review.station_id})}',
            listener_count=review_page.listener_count(everyone, review),
            listener_url=f'{changelist}?{urlencode({"q": listener or ""})}',
            listener_first_text=_("This listener's first review."),
            details_rows=details, details_edit=details_edit, details_name=self.model._meta.verbose_name,
            modules=modules,
        )

    def get_ui_detail_title(self, request, obj):
        return _('%(stars)s-star review of %(station)s') % {'stars': obj.stars, 'station': obj.station.title}

    def get_ui_detail_facts(self, request, obj):
        """The song and the listener's login, as links (the card shows the stars)."""
        facts = []
        if obj.song_id:
            url = reverse('admin:radio_crestin_songs_change', args=(obj.song_id,))
            facts.append(DetailRow(_('Song'), format_html('<a class="el-link" href="{}">{}</a>', url, obj.song)))
        if obj.user_id:
            url = reverse('admin:radio_crestin_appusers_change', args=(obj.user_id,))
            facts.append(DetailRow(_('Listener'), format_html('<a class="el-link" href="{}">{}</a>', url,
                                                              obj.user.email or obj.user.anonymous_id)))
        return facts

    def get_object_actions(self, request, obj):
        """"Hide reply" while the reply shows, "Show reply" while it is hidden; nothing without a reply."""
        hide = reverse('admin:radio_crestin_reviews_hide_station_reply', args=(obj.pk,))
        show = reverse('admin:radio_crestin_reviews_show_station_reply', args=(obj.pk,))
        rest = [action for action in super().get_object_actions(request, obj) if action.url not in (hide, show)]
        if not obj.station_reply or not self.has_change_permission(request, obj):
            return rest
        if obj.station_reply_hidden_at:
            action = ObjectAction(_('Show reply'), show, container='dialog', size='sm', icon='eye')
        else:
            action = ObjectAction(_('Hide reply'), hide, container='dialog', size='sm', icon='eyeoff')
        return [*rest[:1], action, *rest[1:]]  # after "Edit review": hiding is not the page's main action

    @shows_own_page
    @unfold.decorators.action(description=_('Hide reply'), permissions=['change'])
    def hide_station_reply(self, request, object_id):
        review = get_object_or_404(Reviews, pk=object_id)
        if not review.station_reply or review.station_reply_hidden_at:
            return confirm.refused(self, request, review, _('This review has no reply to hide.'))
        if request.method == 'GET' or (request.method == 'POST' and request.POST.get('confirm') != 'yes'):
            return confirm.confirm(self, request, review, title=_('Hide reply?'), submit=_('Hide reply'), lines=[
                _('The reply stops showing under the review on the website and in the apps within seconds. '
                  'The station still sees it in the partner portal, marked hidden, and can no longer change it.'),
            ])
        if request.method != 'POST':
            return HttpResponseNotAllowed(['GET', 'POST'])
        review_replies.hide(review)
        self.log_change(request, review, str(_('Hid the station reply.')))
        return confirm.done(self, request, review, _('Reply hidden'), shown=True)

    @shows_own_page
    @unfold.decorators.action(description=_('Show reply'), permissions=['change'])
    def show_station_reply(self, request, object_id):
        review = get_object_or_404(Reviews, pk=object_id)
        if not review.station_reply_hidden_at:
            return confirm.refused(self, request, review, _('This reply is not hidden.'))
        if request.method == 'GET' or (request.method == 'POST' and request.POST.get('confirm') != 'yes'):
            return confirm.confirm(self, request, review, title=_('Show reply?'), submit=_('Show reply'), lines=[
                _('The reply shows under the review on the website and in the apps again. Nobody is emailed.'),
            ])
        if request.method != 'POST':
            return HttpResponseNotAllowed(['GET', 'POST'])
        review_replies.show(review)
        self.log_change(request, review, str(_('Showed the station reply again.')))
        return confirm.done(self, request, review, _('Reply shown'), shown=True)

    @admin.action(description=_('Verify selected reviews'))
    def verify_reviews(self, request, queryset):
        updated = queryset.update(verified=True)
        self.message_user(request, _('%(count)s reviews verified.') % {'count': updated})

    @admin.action(description=_('Unverify selected reviews'))
    def unverify_reviews(self, request, queryset):
        updated = queryset.update(verified=False)
        self.message_user(request, _('%(count)s reviews unverified.') % {'count': updated})
