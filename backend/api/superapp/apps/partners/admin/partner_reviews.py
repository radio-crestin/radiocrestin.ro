"""A station owner's "Reviews": the public (verified) reviews of its stations, newest first, with views for the
written ones still waiting for a reply, and filters by station and song (`?station=<id>`, `?song=<id>`: the songs
page links here; `?listener=<review id>`: that review's listener's, from its page). A review's page is one
conversation, as staff's (radio_crestin admin/review_page.py): the listener's message in a card, the station's reply
in a band under it; without a reply (or while "Edit reply" is open) the reply box sits there, a mail composer, saved
in place with htmx (the page then shows it: `ui:saved`); "Delete reply" asks in a dialog. The rail beside it goes to
the next unopened review, the newer and the older one, and back to the list, and gives the station's rating and the
listener's other reviews. The reply is public at once (services/reviews.py); a reply the team hid only shows, muted.
The reviewer's address, IP and device, and the other technical fields, are never shown to partners.

Unopened: a review with a message the owner hasn't opened yet is marked in the list (an accent dot, its text bold)
and counted on the sidebar's "Reviews" (partners/badges.py); "Unopened" is the list's first view while there are
any. Opening the review's page marks it opened; the browser's own prefetch of an unopened one is refused, so only
the real opening counts."""
import json

from django import forms
from django.contrib import admin, messages
from django.contrib.admin.utils import unquote
from django.contrib.messages import SUCCESS
from django.contrib.messages.storage.base import Message
from django.db.models import Q
from django.http import HttpResponse, HttpResponseRedirect
from django.template.defaultfilters import linebreaksbr
from django.template.loader import render_to_string
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html
from django.utils.http import urlencode
from django.utils.text import format_lazy
from django.utils.translation import gettext_lazy as _
from unfold.decorators import display

from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.ui import record_views
from superapp.apps.admin_portal.ui.htmx import is_speculation
from superapp.apps.admin_portal.ui.list_views import VIEW_VAR
from superapp.apps.admin_portal.ui.pages import QuickFilter
from superapp.apps.radio_crestin.admin import confirm, review_page
from superapp.apps.radio_crestin.admin.review_page import reviewer_name
from superapp.apps.radio_crestin.admin.reviews import review_tab_title, stars_text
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


def reply_state(review) -> str:
    if review.station_reply_hidden_at:
        return 'hidden'
    if review.station_reply:
        return 'replied'
    return 'waiting' if review.message else 'rating'


class ReplyForm(forms.Form):
    reply = forms.CharField(
        label=_('Your reply'), max_length=MAX_STATION_REPLY_LENGTH, strip=True,
        error_messages={'required': REFUSALS['empty'], 'max_length': REFUSALS['too_long']},
    )


def is_htmx(request) -> bool:
    return request.headers.get('HX-Request') == 'true'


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


class ListenerFilter(admin.SimpleListFilter):
    """The reviews written by the listener of one review (its page's "other reviews by this listener"): by its app
    login or its device, which are never shown; only while one is chosen."""

    title = _('Listener')
    parameter_name = 'listener'

    def lookups(self, request, model_admin):
        # Never empty while one is chosen: Django applies only a filter that has choices (another owner's review:
        # nothing listed).
        if not self.value():
            return []
        review = self.chosen(model_admin.get_queryset(request))
        return [(self.value(), reviewer_name(review) if review else _('Anonymous listener'))]

    def queryset(self, request, queryset):
        if not self.value():
            return queryset
        review = self.chosen(queryset)
        same = review_page.same_listener(review) if review else None
        return queryset.filter(same) if same is not None else queryset.none()

    def chosen(self, reviews):
        value = self.value()
        return reviews.filter(pk=int(value)).first() if value and value.isdigit() else None


@admin.register(PartnerReview, site=superapp_admin_site)
class PartnerReviewAdmin(PartnerModelAdmin):
    # The song (when the review is about one) shows in the review's own cell, so the review keeps the room.
    list_display = ('review_cell', 'reply_status', 'station_name', 'created_at')
    list_filter = (StationFilter, SongFilter, ListenerFilter)
    list_select_related = ('station', 'song__artist')
    search_fields = ('message', 'station_reply', 'song__name')
    ordering = ('-created_at', '-pk')
    readonly_fields = ('message_text',)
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
    # The review column is the table's primary one (admin_portal's table): the stars and song line, then 3 lines.
    ui_primary_lines = 4
    # The review's page: review_page.css (staff's too); the list's review column and the reply box: reviews.css; the
    # box's keys, height and count: reviews.js. A page with its own stylesheet loads in full, not swapped in by boosted
    # navigation (which keeps the previous page's head).
    ui_boost = False

    class Media:
        css = {'all': (review_page.CSS, 'partners/reviews.css')}
        js = ('partners/reviews.js',)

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
        """The stars and the song it is about, then the message on at most 3 lines (reviews.css; the column takes the
        room as the table's primary one); unopened, an accent dot before it and the message bold."""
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



    @display(description=_('Message'))
    def message_text(self, obj):
        if not obj.message:
            return format_html('<span class="text-text-3">{}</span>', _('Stars only, no message'))
        return linebreaksbr(obj.message, autoescape=True)




    # ------------------------------------------------------------ record page

    def get_fieldsets(self, request, obj=None):
        """Nothing as label / value rows: the page is the thread (ui_record_context)."""
        return ((None, {'fields': ('message_text',)}),)

    def ui_record_context(self, request, obj, context):
        """The theme's record page with the conversation as its content (review_page.py): the card in the main
        column, the rail beside it; no field rows, no "Details" (the ID, dates and the technical fields are staff's).
        The tab says "Review of <station> | Reviews"."""
        found = super().ui_record_context(request, obj, context)
        editing = request.GET.get('reply') == 'edit'
        found.update(ui_main_modules=[], ui_rail_modules=[], ui_details_rows=[], ui_detail_sections=[],
                     ui_key_facts=[], ui_cards={'before': {}, 'end': [self.thread_html(request, obj, editing)],
                                                'aside': [self.rail_html(request, obj)]}, **review_tab_title(obj))
        return found

    def thread_html(self, request, review, editing=False):
        return review_page.card_html(request, review, 'partners/admin/review_reply.html',
                                     self.reply_context(request, review, editing))

    def rail_html(self, request, review):
        """Where to go next (the next unopened review first), the station's rating and the listener's other reviews,
        among the owner's public reviews."""
        owned = self.get_queryset(request)
        newer, older = review_page.neighbours(owned, review)
        unopened = owned.filter(reviews.UNOPENED).exclude(pk=review.pk).order_by('-created_at', '-pk').only('pk')
        unopened = unopened.first()
        numbers = review_page.station_numbers(owned, review.station)
        changelist = reverse('admin:partners_partnerreview_changelist')

        def page(found):
            return review_page.keeping_list(self._url('change', found), request) if found else ''

        def listing(**params):
            return f'{changelist}?{urlencode({**params, VIEW_VAR: "all"})}'

        return review_page.rail_html(
            request, newer_url=page(newer), older_url=page(older),
            back_url=review_page.back_to_list(changelist, request),
            unopened={'url': page(unopened), 'left': reviews.unopened_count(owner_for(request)) if unopened else 0},
            station=review.station, station_count=numbers['count'], station_average=numbers['average'],
            station_reviews_url=listing(station=review.station_id),
            listener_count=review_page.listener_count(owned, review), listener_url=listing(listener=review.pk),
            listener_first_text=_("This listener's first review of your stations."),
        )

    def reply_context(self, request, review, editing=False, form=None):
        """The reply under the message: shown, or the box (no reply yet, or `editing`); never for a hidden one."""
        show_form = not review.station_reply_hidden_at and (editing or not review.station_reply or form is not None)
        return {
            'review': review,
            'show_form': show_form,
            'editing': show_form and bool(review.station_reply),
            'form': form or ReplyForm(initial={'reply': review.station_reply}),
            'max_length': MAX_STATION_REPLY_LENGTH,
            'reply_url': self._url('reply', review),
            'remove_url': self._url('remove_reply', review),
            'change_url': self._url('change', review),
        }

    def get_ui_detail_title(self, request, obj):
        return _('Review of %(station)s') % {'station': obj.station.title}

    def get_ui_detail_facts(self, request, obj):
        return []

    def get_ui_detail_summary(self, request, obj):
        return None

    def get_object_actions(self, request, obj):
        """None in the header: the reply is written, changed and deleted under the message."""
        return []

    # ------------------------------------------------------------ the reply, in place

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
        """The reply under the message, in place (htmx): GET the box (`?cancel=1`: the reply again), POST it saved.
        Saved, the record page shows it (`ui:saved`: the thread and the header's status), with a toast; refused, the
        box again with the error under the text. Without JavaScript: back to the review's page, with a message."""
        review = record_views.record_or_404(self, request, object_id)
        change_url = self._url('change', review)
        if review.station_reply_hidden_at:
            if not is_htmx(request):
                messages.error(request, REFUSALS['hidden'])
                return HttpResponseRedirect(change_url)
            return self._reply_fragment(request, review)
        if request.method != 'POST':
            if not is_htmx(request):
                return HttpResponseRedirect(change_url if request.GET.get('cancel') else f'{change_url}?reply=edit')
            return self._reply_fragment(request, review, editing=not request.GET.get('cancel'))
        first = not review.station_reply
        form = ReplyForm(request.POST)
        if form.is_valid():
            try:
                reviews.reply(review, form.cleaned_data['reply'], request.user)
            except ReplyRefused as refused:
                form.add_error('reply', REFUSALS[refused.code])
        if form.errors:
            if not is_htmx(request):
                messages.error(request, form.errors['reply'][0])
                return HttpResponseRedirect(f'{change_url}?reply=edit')
            return self._reply_fragment(request, review, form=form)
        done = _('Reply published') if first else _('Reply saved')
        if not is_htmx(request):
            messages.success(request, done)
            return HttpResponseRedirect(change_url)
        toast = render_to_string('ui/shell/toasts_oob.html', {'messages': [Message(SUCCESS, str(done))]},
                                 request=request)
        return HttpResponse(toast, headers={'HX-Trigger': json.dumps({'ui:saved': {}}), 'HX-Reswap': 'none'})

    def _reply_fragment(self, request, review, editing=False, form=None):
        return TemplateResponse(request, 'partners/admin/review_reply.html',
                                self.reply_context(request, review, editing, form))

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
