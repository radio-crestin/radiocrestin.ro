"""Report stations whose live-streaming pods and HLS streams disagree.

A station with a live-streaming pod (Stations.has_live_pod) has its live
playlist under TRANSCODED_HLS_PREFIX, but the apps only play HLS from an
enabled `station_streams` row of type HLS. Without such a row the pod
transcodes for nobody; with one on our hosts but no pod (transcoding off, a
private station), the apps try a playlist that does not exist. Editors curate
station_streams, so this command only reports, and it exits with status 1 when
it finds anything (for ops checks and CI).
"""

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Exists, OuterRef, Q

from superapp.apps.radio_crestin.models import Stations, StationStreams

# Where the streaming pods publish a transcoded station's playlists
# (StationType.hls_stream_url).
TRANSCODED_HLS_PREFIX = "https://live.radiocrestin.ro/hls/"
# Every address the pods answer on (streaming/controller.py's ingresses):
# live.radiocrestin.ro/<slug>/ and /hls/<slug>/, and the legacy
# hls.radiocrestin.ro/hls/<slug>/, which the editors' streams name.
POD_HLS_PREFIXES = ("https://live.radiocrestin.ro/", "https://hls.radiocrestin.ro/hls/")


def is_pod_hls(url: str) -> bool:
    return url.startswith(POD_HLS_PREFIXES)


def on_pod_hosts() -> Q:
    found = Q()
    for prefix in POD_HLS_PREFIXES:
        found |= Q(stream_url__startswith=prefix)
    return found


class Command(BaseCommand):
    help = (
        "List stations whose live transcoding and enabled HLS streams "
        "disagree. Exits with status 1 when any are found."
    )

    def handle(self, *args, **options):
        problems = [
            *self._transcoded_without_hls(),
            *self._hls_without_pod(),
        ]
        for problem in problems:
            self.stdout.write(problem)
        if problems:
            raise CommandError(
                f"{len(problems)} station(s) need an editor's decision.",
                returncode=1,
            )
        self.stdout.write(self.style.SUCCESS(
            "Pods and HLS streams agree for every station."))

    @staticmethod
    def _transcoded_without_hls():
        """Stations whose pod runs that no app plays over HLS."""
        enabled_hls = StationStreams.objects.filter(
            station=OuterRef('pk'), type='HLS', enabled=True)
        stations = Stations.objects.filter(
            disabled=False, transcode_enabled=True,
        ).filter(~Exists(enabled_hls)).order_by('slug')
        return [
            f"Transcoded without an enabled HLS stream: {s.slug} (add "
            f"{TRANSCODED_HLS_PREFIX}{s.slug}/index.m3u8 or turn "
            f"transcoding off)"
            for s in stations if s.has_live_pod
        ]

    @staticmethod
    def _hls_without_pod():
        """Enabled HLS streams on the pods' hosts of an enabled station
        without a pod: their playlist answers 404. Other hosts' HLS streams
        (TV stations) are fine."""
        streams = StationStreams.objects.filter(
            on_pod_hosts(), type='HLS', enabled=True, station__disabled=False,
        ).select_related('station').order_by('station__slug', 'id')
        return [
            f"HLS stream without a pod: {s.station.slug} "
            f"({s.stream_url}): {s.station.why_no_live_pod}"
            for s in streams if not s.station.has_live_pod
        ]
