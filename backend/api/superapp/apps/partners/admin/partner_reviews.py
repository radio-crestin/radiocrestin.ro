"""A station owner's "Reviews": the public (verified) reviews of its stations, newest first, with views for the
written ones still waiting for a reply, and filters by station and song (`?station=<id>`, `?song=<id>`: the songs
page links here). A review's page shows the station's reply; "Reply" / "Edit reply" open it in a dialog and
"Delete reply" asks first. The reply is public at once (services/reviews.py); a reply the team hid only shows. The
reviewer's address, IP and device are never shown.

Unopened: a review with a message the owner hasn't opened yet is marked in the list (an accent dot, its text bold)
and counted on the sidebar's "Reviews" (partners/badges.py); "Unopened" is the list's first view while there are
any. Opening the review's page marks it opened; the browser's own prefetch of an unopened one is refused, so only
the real opening counts."""
from django import forms
from django.contrib import admin
from django.contrib.admin.utils import unquote
from django.db.models import Q
from django.http import HttpResponse
from django.template.defaultfilters import linebreaksbr
from django.urls import path, reverse
from django.utils.formats import date_format
from django.utils.html import format_html
from django.utils.text import format_lazy
from django.utils.timezone import localtime
from django.utils.translation import gettext_lazy as _
from unfold.decorators import display
from unfold.widgets import UnfoldAdminTextareaWidget

from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.ui import record_views
from superapp.apps.admin_portal.ui.htmx import is_speculation
from superapp.apps.admin_portal.ui.list_views import VIEW_VAR
from superapp.apps.admin_portal.ui.pages import DetailRow, QuickFilter
from superapp.apps.admin_portal.ui.record_actions import ObjectAction
from superapp.apps.radio_crestin.admin import confirm
from superapp.apps.radio_crestin.admin.reviews import stars_text
from superapp.apps.radio_crestin.models import Songs, Stations
from superapp.apps.radio_crestin.models.reviews import MAX_STATION_REPLY_LENGTH
from superapp.apps.radio_crestin.services.review_replies import ReplyRefused

from ..access import owner_for
from ..models import PartnerReview
from ..partner_admin import PartnerModelAdmin
from ..services import reviews

REPLY_STATES = {'waiting': 'warning', 'replied': 'success', 'hidden': 'danger', 'rating': ''}
REFUSALS = {
    'empty': _('Write the reply.'),
    'too_long': format_lazy(_('The reply can have at most {max} characters.'), max=MAX_STATION_REPLY_LENGTH),
    'hidden': _('The Radio Creștin team hid this reply, so it can no longer be changed.'),
}


def when(moment):
    return date_format(localtime(moment), 'j M Y, H:i') if moment else ''


def reply_state(review) -> str:
    if review.station_reply_hidden_at:
        return 'hidden'
    if review.station_reply:
        return 'replied'
    return 'waiting' if review.message else 'rating'


class ReplyForm(forms.Form):
    reply = forms.CharField(
        label=_('Your reply'), max_length=MAX_STATION_REPLY_LENGTH, strip=True,
        help_text=_("Public: it shows under the review on the website and in the apps, with your station's name. If "
                    "the listener left an email address, we send them the reply; you never see their address."),
        widget=UnfoldAdminTextareaWidget(attrs={'rows': 6, 'maxlength': MAX_STATION_REPLY_LENGTH}),
        error_messages={'required': REFUSALS['empty'], 'max_length': REFUSALS['too_long']},
    )


class StationFilter(admin.SimpleListFilter):
    """The owner's own stations only."""

    title = _('Station')
    parameter_name = 'station'

    def lookups(self, request, model_admin):
        owner = owner_for(request)
        if owner is None:
            return []
        # values_list: deferred stations from owner.stations each load their owner_id again (a query per station).
        return [(str(pk), title) for pk, title in
                Stations.objects.filter(owner=owner, disabled=False).order_by('title').values_list('pk', 'title')]

    def queryset(self, request, queryset):
        value = self.value()
        return queryset.filter(station_id=int(value)) if value and value.isdigit() else queryset


class SongFilter(admin.SimpleListFilter):
    """A song's reviews (from the songs page's links): shown only while one is chosen."""

    title = _('Song')
    parameter_name = 'song'

    def lookups(self, request, model_admin):
        value = self.value()
        song = Songs.objects.select_related('artist').filter(pk=int(value)).first() if value and value.isdigit() \
            else None
        return [(str(song.pk), str(song))] if song else []

    def queryset(self, request, queryset):
        value = self.value()
        return queryset.filter(song_id=int(value)) if value and value.isdigit() else queryset


@admin.register(PartnerReview, site=superapp_admin_site)
class PartnerReviewAdmin(PartnerModelAdmin):
    # The song (when the review is about one) shows in the review's own cell, so the review keeps the room.
    list_display = ('review_cell', 'reply_status', 'station_name', 'created_at')
    list_filter = (StationFilter, SongFilter)
    list_select_related = ('station', 'song__artist')
    search_fields = ('message', 'station_reply', 'song__name')
    ordering = ('-created_at', '-pk')
    readonly_fields = ('station_name', 'song_name', 'rating', 'message_text', 'created_at', 'reply_text',
                       'reply_written', 'reply_visibility')
    ui_status_column = 'reply_status'
    ui_edit_action = False
    ui_quick_filters = (
        QuickFilter('unopened', _('Unopened'), q=reviews.UNOPENED),
        QuickFilter('unanswered', _('Not replied'), q=reviews.WITH_MESSAGE & Q(station_reply='')),
        QuickFilter('replied', _('Replied'), q=~Q(station_reply='')),
        QuickFilter('low', _('1–2 stars'), q=Q(stars__lte=2)),
    )
    ui_empty_text = _('Reviews appear here when listeners rate your stations on the website or in the apps.')
    # The unopened ones first while there are any (changelist_view shows all once they're opened).
    ui_default_view = 'unopened'
    # The review column's room and its 3 lines: reviews_list.css. A page with its own stylesheet loads in full, not
    # swapped in by boosted navigation (which keeps the previous page's head).
    ui_boost = False

    class Media:
        css = {'all': ('partners/reviews_list.css',)}

    def partner_queryset(self, request, queryset):
        return reviews.of_owner(queryset, owner_for(request))

    def changelist_view(self, request, extra_context=None):
        if VIEW_VAR not in request.GET and not reviews.unopened_count(owner_for(request)):
            request.GET = request.GET.copy()
            request.GET[VIEW_VAR] = 'all'
        return super().changelist_view(request, extra_context)

    def change_view(self, request, object_id, form_url='', extra_context=None):
        """The owner opening the review's page marks it opened, the first time, before the page (and its sidebar
        badge) is drawn."""
        review = self.get_object(request, unquote(object_id)) if request.method == 'GET' and \
            self.has_view_permission(request) else None
        if review is not None and is_speculation(request):
            # The browser fetching ahead (the pointer resting on a row) isn't the owner opening it: refused while it
            # is unopened, so the click loads it for real.
            if review.owner_opened_at is None:
                return HttpResponse(status=503, headers={'Cache-Control': 'no-store'})
        elif review is not None:
            reviews.mark_opened(review)
        return super().change_view(request, object_id, form_url, extra_context)

    def get_ui_search_placeholder(self, request):
        return _('Search by message, reply or song')

    # ------------------------------------------------------------ columns and rows

    @display(description=_('Review'), ordering='created_at')
    def review_cell(self, obj):
        """The stars and the song it is about, then the message on at most 3 lines (reviews_list.css: the column takes
        the room); unopened, an accent dot before it and the message bold."""
        unopened = bool(obj.message) and obj.owner_opened_at is None
        meta = format_html('<span class="partner-review-meta">{}{}</span>', stars_text(obj.stars),
                           format_html(' · <span class="text-text-2">{}</span>', obj.song) if obj.song_id else '')
        text = format_html('<span class="partner-review-text {}">{}</span>',
                           'is-unopened' if unopened else 'text-text-2' if obj.message else 'text-text-3',
                           obj.message or _('Stars only, no message'))
        if not unopened:
            return format_html('{}{}', meta, text)
        return format_html('<span class="flex items-start gap-2"><span class="el-notif-dot"><span class="el-sr">{}</span>'
                           '</span><span class="min-w-0">{}{}</span></span>', _('Unopened'), meta, text)

    @display(description=_('Reply'), label=REPLY_STATES)
    def reply_status(self, obj):
        texts = {'waiting': _('Not replied'), 'replied': _('Replied'), 'hidden': _('Hidden by the team'),
                 'rating': _('No message')}
        state = reply_state(obj)
        return state, texts[state]

    @display(description=_('Station'), ordering='station__title')
    def station_name(self, obj):
        return obj.station.title

    @display(description=_('Song'))
    def song_name(self, obj):
        return str(obj.song) if obj.song_id else None

    @display(description=_('Rating'))
    def rating(self, obj):
        return stars_text(obj.stars)

    @display(description=_('Message'))
    def message_text(self, obj):
        if not obj.message:
            return format_html('<span class="text-text-3">{}</span>', _('Stars only, no message'))
        return linebreaksbr(obj.message, autoescape=True)

    @display(description=_('Reply'))
    def reply_text(self, obj):
        if not obj.station_reply:
            return format_html('<span class="text-text-3">{}</span>', _('No reply yet.'))
        return linebreaksbr(obj.station_reply, autoescape=True)

    @display(description=_('Written'))
    def reply_written(self, obj):
        return when(obj.station_reply_at) if obj.station_reply else None

    @display(description=_('Visibility'))
    def reply_visibility(self, obj):
        if not obj.station_reply:
            return None
        if obj.station_reply_hidden_at:
            return _('Hidden by the Radio Creștin team')
        return _('Shown under the review on the website and in the apps')

    # ------------------------------------------------------------ record page

    def get_fieldsets(self, request, obj=None):
        """The review, then the reply: only the rows that have something to say."""
        review = ('station_name', 'song_name', 'rating', 'message_text') if obj and obj.song_id else \
            ('station_name', 'rating', 'message_text')
        reply = ('reply_text', 'reply_written', 'reply_visibility') if obj and obj.station_reply else ('reply_text',)
        return ((_('Review'), {'fields': review}), (_('Your reply'), {'fields': reply}))

    def get_ui_detail_title(self, request, obj):
        return _('%(stars)s-star review of %(station)s') % {'stars': obj.stars, 'station': obj.station.title}

    def get_ui_detail_facts(self, request, obj):
        facts = [DetailRow(_('Rating'), stars_text(obj.stars)), DetailRow(_('Written'), when(obj.created_at))]
        if obj.song_id:
            facts.append(DetailRow(_('Song'), str(obj.song)))
        return facts

    def get_ui_detail_summary(self, request, obj):
        if obj.station_reply_hidden_at:
            return _('The Radio Creștin team hid your reply: it no longer shows on the website or in the apps. Write '
                     'to contact@radiocrestin.ro with any question.')
        return _('Your reply shows under the review on the website and in the apps. Listeners who left an email '
                 'address get it by email; you never see their address.')

    def get_object_actions(self, request, obj):
        """"Reply", or "Edit reply" and "Delete reply"; a reply the team hid can't be changed (said why)."""
        reply_url, remove_url = self._url('reply', obj), self._url('remove_reply', obj)
        rest = [action for action in super().get_object_actions(request, obj)
                if action.url not in (reply_url, remove_url) and action.icon != 'history']  # history: staff only
        if obj.station_reply_hidden_at:
            return [ObjectAction(_('Edit reply'), '', icon='edit', disabled_reason=REFUSALS['hidden']), *rest]
        if obj.station_reply:
            return [ObjectAction(_('Edit reply'), reply_url, kind='primary', container='dialog', icon='edit'),
                    ObjectAction(_('Delete reply'), remove_url, kind='danger', container='dialog', size='sm',
                                 icon='trash'), *rest]
        return [ObjectAction(_('Reply'), reply_url, kind='primary', container='dialog', icon='message'), *rest]

    # ------------------------------------------------------------ the reply's dialogs

    def get_urls(self):
        view = self.admin_site.admin_view
        return [
            path('<path:object_id>/reply/', view(self.reply_view), name='partners_partnerreview_reply'),
            path('<path:object_id>/remove-reply/', view(self.remove_reply_view),
                 name='partners_partnerreview_remove_reply'),
        ] + super().get_urls()

    def _url(self, name, obj):
        return reverse(f'admin:partners_partnerreview_{name}', args=(obj.pk,))

    def reply_view(self, request, object_id):
        """Write or edit the reply in a dialog over the review; public once saved."""
        review = record_views.record_or_404(self, request, object_id)
        if review.station_reply_hidden_at:
            return confirm.refused(self, request, review, REFUSALS['hidden'])
        first = not review.station_reply
        form = ReplyForm(request.POST if request.method == 'POST' else None,
                         initial={'reply': review.station_reply})
        if request.method == 'POST' and form.is_valid():
            try:
                reviews.reply(review, form.cleaned_data['reply'], request.user)
            except ReplyRefused as refused:
                form.add_error('reply', REFUSALS[refused.code])
            else:
                return record_views.saved_response(
                    self, request, review, toast=str(_('Reply published') if first else _('Reply saved')))
        return record_views.dialog_response(request, {
            **self.admin_site.each_context(request),
            'title': _('Reply to the review') if first else _('Edit reply'),
            'quote': review.message or '',
            'form': form, 'url': self._url('reply', review), 'size': 'md',
            'cancel': reverse('admin:partners_partnerreview_change', args=(review.pk,)),
            'submit': _('Publish reply') if first else _('Save reply'),
            'opts': self.opts, 'original': review,
        })

    def remove_reply_view(self, request, object_id):
        review = record_views.record_or_404(self, request, object_id)
        if review.station_reply_hidden_at or not review.station_reply:
            return confirm.refused(self, request, review, REFUSALS['hidden'] if review.station_reply else
                                   _('This review has no reply.'))
        if request.method != 'POST' or request.POST.get('confirm') != 'yes':
            return confirm.confirm(self, request, review, title=_('Delete reply?'), submit=_('Delete reply'),
                                   danger=True, lines=[_('It stops showing under the review on the website and in '
                                                         'the apps. An email already sent to the listener stays.')])
        reviews.delete_reply(review)
        return confirm.done(self, request, review, _('Reply deleted'), shown=True)
