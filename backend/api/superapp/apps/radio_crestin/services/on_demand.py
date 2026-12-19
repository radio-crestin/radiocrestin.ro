"""Whether a song may be offered on demand (`Songs.on_demand_available`).

Its YouTube channel (the uploader of its recording), its artist and the song itself can each be
approved or refused (`OnDemand`). A song is available when at least one of the three approves and
none refuses: one refusal always wins.

The flag is stored on the song, so the apps' query is one indexed filter with no joins. It is
brought up to date with set-based UPDATEs that write only the songs whose flag changes, whenever
a decision changes (the admin) or a song gets its recording's channel (the lyrics worker).
"""
from django.db.models import Exists, OuterRef, Q, QuerySet

from ..models import Artists, OnDemand, Songs, YoutubeChannel


def _decided(value: str) -> Q:
    """Songs that their own, their artist's or their channel's decision sets to `value`."""
    artist = Artists.objects.filter(pk=OuterRef('artist_id'), on_demand=value)
    channel = YoutubeChannel.objects.filter(recordings__song=OuterRef('pk'), on_demand=value)
    return Q(on_demand=value) | Q(Exists(artist)) | Q(Exists(channel))


def available() -> Q:
    return _decided(OnDemand.APPROVED) & ~_decided(OnDemand.REFUSED)


def upsert(songs: QuerySet) -> int:
    """Brings the flag of `songs` up to date; returns how many changed."""
    rule = available()
    changed = songs.filter(rule, on_demand_available=False).update(on_demand_available=True)
    return changed + songs.filter(~rule, on_demand_available=True).update(on_demand_available=False)


def songs_of_channels(channels) -> QuerySet:
    return Songs.objects.filter(recording__channel__in=channels)


def songs_of_artists(artists) -> QuerySet:
    return Songs.objects.filter(artist__in=artists)
