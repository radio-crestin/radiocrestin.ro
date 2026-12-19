"""A station owner's "My stations" list (PartnerStationAdmin): each of its stations with what it would look at first,
in one query for the page (annotations, no query per row), and tabs and filters to find one.

Columns: the station (logo, name, its site; "Not shown yet", "Removal requested", "To check" under it), its stream
(Live / Down for 2 h / Not checked), listeners now, the peak and the average of the last PERIOD_DAYS whole days,
uptime over the same days, the rating (its verified reviews; the unopened written ones as an accent count) and
the song playing (muted when stale). On a phone a card: the station with its listeners now, and its stream.

How they count, as the owner's home page does (services/stats.py, radio_crestin services/uptime.py):
- Listeners now: the station's own count if reported in the last hour, plus Radio Creștin's stream (sessions active
  in the last minute); "—" when neither.
- Peak and average: the listening days (StationListeningDay) of the last PERIOD_DAYS days before today (today's
  numbers come tomorrow): the most listeners at once, and the average, its server's (time-weighted while it reported
  a count) and Radio Creștin's HLS listeners (over the minutes recorded) together; "—" when neither counted.
- Uptime: 1 − time down / time watched over the last PERIOD_DAYS days, from the outage log; watched from when the
  log began or the station was made, whichever is later; "—" for a station never checked. The same as
  uptime.per_station, computed in the query so the column sorts.
- Rating: the average stars of its verified reviews and how many; unopened: verified reviews with a message the owner
  hasn't opened (partners services/reviews.py UNOPENED).
- To check: a station the owner's stations guide hasn't gone through yet (services/onboarding.py stations_left).
Sorting puts a station without a number with the lowest (no listeners, no rating, never checked).
"""
from __future__ import annotations

from datetime import timedelta
from urllib.parse import urlsplit

import unfold.decorators
from django.contrib import admin
from django.db.models import (
    Avg, Case, Count, DateTimeField, DurationField, Exists, ExpressionWrapper, F, FloatField, IntegerField, Max,
    OuterRef, Q, Subquery, Sum, Value, When,
)
from django.db.models.functions import Coalesce, Extract, Greatest, Least, NullIf
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import number_format
from django.utils.html import format_html, format_html_join
from django.utils.translation import gettext_lazy as _, ngettext

from superapp.apps.admin_portal.templatetags.ui import icon, pill
from superapp.apps.admin_portal.ui.pages import QuickFilter
from superapp.apps.radio_crestin.admin import station_display as show
from superapp.apps.radio_crestin.models import (
    ListeningSessions, Reviews, StationListeningDay, StationOutage,
)
from superapp.apps.radio_crestin.services import listening_days, overview, uptime

from ..services import reviews as owner_reviews
from ..services import station_reviews

PERIOD_DAYS = 7

STREAM_LABELS = {show.UP: 'success', show.DOWN: 'danger', show.NOT_REPORTING: 'warning', show.NOT_CHECKED: '',
                 show.DISABLED: ''}
STREAM_WORDS = {show.UP: _("Live"), show.NOT_REPORTING: _("Not checked lately"), show.NOT_CHECKED: _("Not checked"),
                show.DISABLED: _("Station disabled")}


# The numbers, as annotations -----------------------------------------------------------------------------------------

def _listeners_now(now):
    """(the station's own count if reported in the last hour, else NULL; Radio Creștin's listeners now)."""
    reported = Case(When(latest_station_now_playing__updated_at__gte=now - overview.FRESH_REPORT,
                         then=F('latest_station_now_playing__listeners')), output_field=IntegerField())
    ours = (ListeningSessions.objects
            .filter(station_id=OuterRef('pk'), is_active=True, last_activity__gte=now - overview.LIVE_SESSION)
            .order_by().values('station_id').annotate(n=Count('pk')).values('n'))
    return reported, Coalesce(Subquery(ours, output_field=IntegerField()), Value(0))


def _listening_days(now):
    """(the peak, the average: its server's and our HLS listeners together) of the last PERIOD_DAYS days before
    today."""
    today = listening_days.local_day(now)
    days = (StationListeningDay.objects
            .filter(station_id=OuterRef('pk'), day__gte=today - timedelta(days=PERIOD_DAYS), day__lt=today)
            .order_by().values('station_id'))
    peak = days.annotate(peak=Max(Coalesce('total_peak_listeners', 'peak_listeners'))).values('peak')
    servers = Sum('listener_seconds') * 1.0 / NullIf(Sum('reported_seconds'), 0)
    hls = Sum('hls_listener_seconds') * 1.0 / NullIf(Sum('hls_recorded_seconds'), 0)
    together = Coalesce(servers + hls, servers, hls, output_field=FloatField())  # None: neither counted
    average = days.annotate(average=together).values('average')
    return Subquery(peak, output_field=IntegerField()), Subquery(average, output_field=FloatField())


def _uptime(now):
    """Percent up over the last PERIOD_DAYS days (NULL: never checked, or the log hadn't begun), as
    uptime.per_station: each station watched from the window's start, the log's or its own creation, the latest."""
    began = uptime.log_started()
    if began is None:
        return Value(None, output_field=FloatField())
    start = now - timedelta(days=PERIOD_DAYS)

    def since(created_at):
        return Greatest(Value(start), Value(began), created_at, output_field=DateTimeField())

    overlap = ExpressionWrapper(
        Least(Coalesce('ended_at', Value(now)), Value(now)) - Greatest('started_at', since(OuterRef('created_at'))),
        output_field=DurationField())
    down = (StationOutage.objects
            .filter(station_id=OuterRef('pk'), started_at__lt=now)
            .filter(Q(ended_at__isnull=True) | Q(ended_at__gt=since(OuterRef('created_at'))))
            .order_by().values('station_id').annotate(total=Sum(overlap)).values('total'))
    watched = Extract(ExpressionWrapper(Value(now) - since(F('created_at')), output_field=DurationField()), 'epoch')
    down_seconds = Extract(Coalesce(Subquery(down, output_field=DurationField()), Value(timedelta(0))), 'epoch')
    percent = ExpressionWrapper(100 * (1 - down_seconds * 1.0 / NullIf(watched, 0)), output_field=FloatField())
    return Case(When(latest_station_uptime__isnull=True, then=Value(None)), default=percent, output_field=FloatField())


def _reviews():
    """(average stars, how many, how many unopened) of the station's verified reviews."""
    verified = Reviews.objects.filter(station_id=OuterRef('pk'), verified=True).order_by().values('station_id')
    rating = verified.annotate(rating=Avg('stars')).values('rating')
    count = verified.annotate(n=Count('pk')).values('n')
    unopened = verified.filter(owner_reviews.UNOPENED).annotate(n=Count('pk')).values('n')
    return (Subquery(rating, output_field=FloatField()),
            Coalesce(Subquery(count, output_field=IntegerField()), Value(0)),
            Coalesce(Subquery(unopened, output_field=IntegerField()), Value(0)))


def _guided():
    """Whether the owner reviewed the station: saved its details or confirmed them (services/station_reviews.py;
    the stations guide is gone)."""
    return station_reviews.reviewed()


def needs_check_q():
    return station_reviews.needs_review_q()


def with_numbers(queryset, now=None):
    """The list's stations with their numbers (one query): listeners now, peak, average, uptime, rating."""
    now = now or timezone.now()
    reported, ours = _listeners_now(now)
    peak, average = _listening_days(now)
    rating, review_count, unopened = _reviews()
    return queryset.annotate(
        reported_now=reported, ours_now=ours, listeners_now=Coalesce(reported, Value(0)) + ours,
        peak_listeners=peak, average_listeners=average, uptime_percent=_uptime(now),
        rating=rating, review_count=review_count, unopened_reviews=unopened, guided=_guided(),
    )


# Tabs and filters ----------------------------------------------------------------------------------------------------

def unopened_reviews_q():
    return Q(Exists(Reviews.objects.filter(owner_reviews.UNOPENED, station_id=OuterRef('pk'), verified=True)))


class ListenersFilter(admin.SimpleListFilter):
    title = _("Listeners now")
    parameter_name = 'listeners'

    def lookups(self, request, model_admin):
        return [('some', _("With listeners")), ('none', _("No listeners"))]

    def queryset(self, request, queryset):
        if self.value() == 'some':
            return queryset.filter(listeners_now__gt=0)
        if self.value() == 'none':
            return queryset.filter(listeners_now=0)
        return queryset


class RatingFilter(admin.SimpleListFilter):
    title = _("Rating")
    parameter_name = 'rating'

    def lookups(self, request, model_admin):
        return [('4', _("4 stars and up")), ('low', _("Under 3 stars")), ('none', _("No reviews yet"))]

    def queryset(self, request, queryset):
        if self.value() == '4':
            return queryset.filter(rating__gte=4)
        if self.value() == 'low':
            return queryset.filter(rating__lt=3)
        if self.value() == 'none':
            return queryset.filter(review_count=0)
        return queryset


# The list ------------------------------------------------------------------------------------------------------------

def _number(value):
    return None if value is None else round(value)


def _site(url):
    host = urlsplit(url or '').netloc
    return host.removeprefix('www.') if host else ''


class PartnerStationList:
    """The columns, tabs, filters and sorting of "My stations" (before PartnerModelAdmin in the admin's bases)."""

    list_display = ('station_cell', 'stream_cell', 'listeners_cell', 'peak_cell', 'average_cell', 'uptime_cell',
                    'rating_cell', 'now_playing_cell')
    ui_status_column = 'stream_cell'
    ui_card_facts = 0  # a phone card: the station (its listeners under its name) and its stream
    search_fields = ('title',)
    ordering = ('title',)
    list_filter = (ListenersFilter, RatingFilter)
    ui_quick_filters = (
        QuickFilter('live', _("Live"), q=show.stream_works_q),
        QuickFilter('down', _("Down"), q=show.down_q),
        QuickFilter('to_check', _("To check"), q=needs_check_q),
        QuickFilter('unopened', _("With unopened reviews"), q=unopened_reviews_q),
    )

    def get_queryset(self, request):
        return with_numbers(super().get_queryset(request))

    def station_notes(self, obj):
        """The pills after a station's name: (tone, words)."""
        return [] if getattr(obj, 'guided', True) else [('info', _("To check"))]

    @unfold.decorators.display(description=_("Station"), ordering='title')
    def station_cell(self, obj):
        notes = format_html_join('', '{}', ((pill(tone, words),) for tone, words in self.station_notes(obj)))
        site = _site(obj.website)
        under = format_html('<span class="el-muted text-xs max-sm:hidden">{}</span>', site) if site else ''
        listeners = self.listeners_cell(obj)
        if listeners is not None:
            words = ngettext('%(count)d listener now', '%(count)d listeners now', listeners) % {'count': listeners}
            under = format_html('{}<span class="el-muted text-xs sm:hidden">{}</span>', under, words)
        # Its state goes under the name, never beside it: a phone's card would cut it ("De verifica", RADIO-040).
        notes = format_html('<span class="flex flex-wrap gap-1">{}</span>', notes) if notes else ''
        return format_html('<span class="inline-flex items-center gap-2.5 align-middle">{}<span class="flex min-w-0 flex-col '
                           'max-sm:whitespace-normal max-sm:wrap-anywhere">'
                           '<span>{}</span>{}{}</span></span>', show.picture(show.station_logo(obj), size=32),
                           obj.title, notes, under)

    @unfold.decorators.display(description=_("Stream"), label=STREAM_LABELS)
    def stream_cell(self, obj):
        key = show.stream_state(obj)
        if key == show.DOWN and obj.latest_station_uptime.status_since:
            return key, show.down_for(obj.latest_station_uptime)
        return key, STREAM_WORDS.get(key, show.UPTIME_WORDS[key])

    @unfold.decorators.display(description=_("Listeners now"), ordering='listeners_now')
    def listeners_cell(self, obj):
        if obj.reported_now is None and not obj.ours_now:
            return None
        return obj.listeners_now

    @unfold.decorators.display(description=_("Peak, 7 days"), ordering=Coalesce('peak_listeners', Value(0)))
    def peak_cell(self, obj):
        return obj.peak_listeners

    @unfold.decorators.display(description=_("Average, 7 days"),
                               ordering=Coalesce('average_listeners', Value(0.0)))
    def average_cell(self, obj):
        return _number(obj.average_listeners)

    @unfold.decorators.display(description=_("Uptime, 7 days"), ordering=Coalesce('uptime_percent', Value(-1.0)))
    def uptime_cell(self, obj):
        if obj.uptime_percent is None:
            return None
        value = max(min(obj.uptime_percent, 100.0), 0.0)
        shown = number_format(value, decimal_pos=0 if value in (0.0, 100.0) else 1)
        return format_html('{}&nbsp;%', shown)

    @unfold.decorators.display(description=_("Rating"), ordering=Coalesce('rating', Value(0.0)))
    def rating_cell(self, obj):
        if not obj.review_count:
            return None
        count = ngettext('%(count)d review', '%(count)d reviews', obj.review_count) % {'count': obj.review_count}
        rating = format_html('<span class="inline-flex items-center gap-1" title="{}">{} {} <span class="el-muted">'
                             '({})</span></span>', count, icon('star', size=14),
                             number_format(obj.rating, decimal_pos=1), obj.review_count)
        if not obj.unopened_reviews:
            return rating
        unopened = ngettext('%(count)d unopened review', '%(count)d unopened reviews', obj.unopened_reviews) % {
            'count': obj.unopened_reviews}
        url = f"{reverse('admin:partners_partnerreview_changelist')}?station={obj.pk}&view=unopened"
        return format_html('{} <a class="el-nav-badge" href="{}" title="{}" aria-label="{}">{}</a>', rating, url,
                           unopened, unopened, obj.unopened_reviews)

    @unfold.decorators.display(description=_("Now playing"))
    def now_playing_cell(self, obj):
        now_playing = obj.latest_station_now_playing
        if now_playing is None or now_playing.song is None:
            return None
        now_playing.station = obj
        words = show.song_words(now_playing.song)
        if show.is_stale(now_playing):
            return format_html('<span class="el-muted" title="{}">{}</span>', _("Not updated lately"), words)
        return words
