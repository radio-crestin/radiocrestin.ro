from datetime import timedelta

from django.contrib import admin, messages
from django.db.models import Count
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.translation import gettext_lazy as _, ngettext

from superapp.apps.admin_portal.sites import superapp_admin_site
from ..models import Songs, SongWithoutLyrics
from ..models.songs import NotASong
from .songs import LYRICS_SECTION, SongsAdmin

# How far back plays count: a week evens out the stations' daily and weekly programmes.
PLAYED_WITHIN = timedelta(days=7)


def most_played_without_lyrics(queryset):
    """The songs of `queryset` played lately that have no lyrics and are songs, with their plays
    and stations; most played first. A play is a song start: listener-count rows repeat it."""
    since = timezone.now() - PLAYED_WITHIN
    return (queryset
            .filter(has_lyrics=False, lyrics_not_needed=False, played_history__timestamp__gte=since)
            .annotate(plays=Count(Coalesce('played_history__song_started_at', 'played_history__timestamp'),
                                  distinct=True),
                      station_count=Count('played_history__station', distinct=True)))


@admin.register(SongWithoutLyrics, site=superapp_admin_site)
class SongsWithoutLyricsAdmin(SongsAdmin):
    """Where editors type lyrics: the songs listeners heard most this week that have none.

    A row opens the song's usual form; once it has lyrics, or is marked as not a song, it leaves
    the list. Anyone who may edit songs may use it.
    """
    ui_section = LYRICS_SECTION
    # Not the Songs list's views, hidden columns or reviews: this list ranks by its own plays.
    ui_quick_filters = ()
    default_hidden_columns = ()
    list_display = ['song_cell', 'artist_link', 'plays', 'station_count', 'looked_up_on_lrclib']
    list_filter = []
    search_fields = ['name', 'artist__name']
    actions = ['mark_not_a_song']

    @staticmethod
    def ranks(request):
        """Only the list ranks songs: the form must still open a song once it has lyrics."""
        return bool(request.resolver_match and request.resolver_match.url_name.endswith('_changelist'))

    def get_queryset(self, request):
        if not self.ranks(request):
            return super().get_queryset(request)
        # Counted before sorting: the admin's own queryset sorts by `plays` before it exists.
        songs = most_played_without_lyrics(self.model._default_manager.select_related('artist'))
        return songs.order_by(*self.get_ordering(request))

    def get_ordering(self, request):
        return ('-plays', '-id') if self.ranks(request) else super().get_ordering(request)

    def get_search_results(self, request, queryset, search_term):
        # Django's own search: SongsAdmin's trigram search would drop the ranking.
        return admin.ModelAdmin.get_search_results(self, request, queryset, search_term)

    @admin.display(description=_("Plays (7 days)"), ordering='plays')
    def plays(self, obj):
        return obj.plays

    @admin.display(description=_("Stations"), ordering='station_count')
    def station_count(self, obj):
        return obj.station_count

    @admin.display(description=_("Looked up on LRCLIB"), ordering='lyrics_checked_at')
    def looked_up_on_lrclib(self, obj):
        if obj.lyrics_checked_at:
            return _("Yes, none there")
        return _("Not yet")

    @admin.action(description=_("Mark as not a song (jingle, promo, news, sermon, reading, instrumental)"),
                  permissions=['change'])
    def mark_not_a_song(self, request, queryset):
        chosen = Songs.objects.filter(pk__in=[song.pk for song in queryset])
        chosen.filter(not_a_song='').update(not_a_song=NotASong.MARKED)
        marked = chosen.update(lyrics_not_needed=True)
        self.message_user(request, ngettext(
            "%d item marked as not a song: it leaves this list.",
            "%d items marked as not songs: they leave this list.", marked) % marked, messages.SUCCESS)

    def has_view_permission(self, request, obj=None):
        return request.user.has_perm('radio_crestin.view_songs') or self.has_change_permission(request, obj)

    def has_change_permission(self, request, obj=None):
        return request.user.has_perm('radio_crestin.change_songs')

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
