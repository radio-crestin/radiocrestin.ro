import secrets

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _
from .station_groups import StationGroups
from ...storage.config import get_public_storage


class MetadataTimestampSource(models.TextChoices):
    ID3_METADATA = 'id3_metadata', _('ID3 Stream Metadata')
    SCRAPER = 'scraper', _('External Scraper (periodic)')


# Named `StationKind` (not `StationType`) to avoid colliding with the Strawberry
# GraphQL type `StationType`, which is auto-generated from the Stations model.
class StationKind(models.TextChoices):
    RADIO = 'radio', _('Radio')
    TV = 'tv', _('TV')
    PLAYLIST = 'playlist', _('Playlist')


# The /api/v1/station-playlist endpoint caches per 5-second window: a
# shorter refresh would only fetch the same answer again.
PLAYLIST_REFRESH_MIN_SECONDS = 5
class Platform(models.TextChoices):
    """Where Radio Creștin shows stations. The apps each know their own key; CarPlay is part of the iPhone
    app and Android Auto (with car radios and watches) of the Android app, so they show the phone's list."""
    WEB = 'web', _('Website')
    IOS = 'ios', _('iPhone, iPad and CarPlay')
    ANDROID = 'android', _('Android and Android Auto')
    APPLE_TV = 'apple_tv', _('Apple TV')
    ANDROID_TV = 'android_tv', _('Android TV')
    DESKTOP = 'desktop', _('Mac, Windows and Linux')


def all_platforms() -> list[str]:
    return list(Platform.values)


class Stations(models.Model):
    created_at = models.DateTimeField(_("Created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("Updated at"), auto_now=True)
    disabled = models.BooleanField(_("Disabled"), default=False)
    is_public = models.BooleanField(
        _("Public"),
        default=True,
        help_text=_("Public stations appear in all public APIs. Private stations are only visible to the allowlisted devices below."),
    )
    order = models.IntegerField(_("Order"), default=0) # deprecated, use station_order instead
    station_order = models.FloatField(_("Station Order"), default=0)
    slug = models.SlugField(_("Slug"))
    title = models.TextField(_("Title"))
    station_type = models.CharField(
        _("Station Type"),
        max_length=16,
        choices=StationKind.choices,
        default=StationKind.RADIO,
        help_text=_("Radio stream, TV stream, or a managed playlist of media items"),
    )
    playlist_api_key = models.CharField(
        _("Playlist API Key"),
        max_length=64,
        blank=True,
        default="",
        db_index=True,
        help_text=_("Authorizes external playlist updates for this station only (X-Api-Key header on POST /api/v1/station-playlist/update). Auto-generated for playlist stations."),
    )
    playlist_refresh_seconds = models.PositiveIntegerField(
        _("Playlist Refresh (seconds)"),
        blank=True,
        null=True,
        validators=[MinValueValidator(PLAYLIST_REFRESH_MIN_SECONDS)],
        help_text=_("Playlist stations only: how often the apps fetch the playlist again while it plays or its page is open, so new or removed items show without reopening it. Empty: the apps' default (the list refreshes only while its page is open). At least 5 seconds."),
    )
    hidden_platforms = models.JSONField(
        _("Hidden on"), default=list, blank=True,
        help_text=_("Platforms where the station never shows, whatever its agreement says."),
    )
    platforms = models.JSONField(
        _("Shows on"), default=all_platforms, blank=True, editable=False,
        help_text=_("Computed (services/station_platforms.py) from \"Hidden on\", the station's agreement and the "
                    "Station Platform Settings. The apps show the station only on these; with none, the API leaves "
                    "it out."),
    )
    owner = models.ForeignKey(
        'radio_crestin.StationOwner', verbose_name=_("Owner"), on_delete=models.SET_NULL, null=True, blank=True,
        related_name='stations',
        help_text=_("Who owns the station: its update emails go to the owner, with all the owner's stations."),
    )
    website = models.URLField(_("Website"))
    email = models.TextField(_("Email"), blank=True, null=False, default="",
                             help_text=_("For listeners. Empty: the owner's public email."))
    phone = models.CharField(_("Public phone"), max_length=40, blank=True, default="",
                             help_text=_("The number listeners can call. Empty: the owner's."))
    whatsapp = models.CharField(_("WhatsApp"), max_length=40, blank=True, default="",
                                help_text=_("The number listeners can write to on WhatsApp. Empty: the owner's."))
    transcode_enabled = models.BooleanField(_("Live Transcoding"), default=True)
    stream_url = models.URLField(_("Stream URL"))
    audio_gain_db = models.FloatField(
        _("Audio Gain (dB)"),
        default=0.0,
        validators=[MinValueValidator(-20), MaxValueValidator(20)],
        help_text=_("Volume change so every station plays about as loud (-16 LUFS): applied to the live HLS stream, and also by the website and app when they play the direct stream (they read it from the API). Negative makes the station quieter, positive louder (with a peak limiter). Measure it with backend/streaming/tools/measure_loudness.py. A change restarts the station's stream pod within a minute."),
    )

    # Metadata timestamp source configuration
    metadata_timestamp_source = models.CharField(
        _("Metadata Timestamp Source"),
        max_length=20,
        choices=MetadataTimestampSource.choices,
        default=MetadataTimestampSource.SCRAPER,
        help_text=_("Which detection method triggers metadata scraping: ID3 tags or periodic scraper interval"),
    )
    metadata_scrape_interval = models.IntegerField(
        _("Metadata Scrape Interval (seconds)"),
        default=30,
        help_text=_("How often to scrape metadata when using 'scraper' timestamp source"),
    )
    id3_metadata_delay_offset = models.FloatField(
        _("ID3 Metadata Delay Offset (seconds)"),
        default=0.0,
        help_text=_("Seconds the stream's ID3/ICY title arrives after the audio change. Positive: the title arrives late, so the song is dated earlier by this much. Negative: the title arrives early, so the song is dated later. Applied to the API history and to the HLS playlist tags alike. Keep it within ±30: songs are never dated more than 45 s before they are reported. Set from the station's audio while \"Set the delay from the audio\" is on."),
    )
    id3_metadata_delay_offset_auto = models.BooleanField(
        _("Set the delay from the audio"),
        default=True, db_default=True,
        help_text=_("Sets the ID3 delay offset from the station's own audio: for each song whose recording we have, when its title was read against when the song was heard, the median of the last 3 songs (services/station_metadata_delay.py). Turn it off to set the offset by hand."),
    )
    id3_metadata_delay_offset_measured_at = models.DateTimeField(
        _("Delay set from the audio at"),
        null=True, blank=True, editable=False,
        help_text=_("When the ID3 delay offset was last set from the station's audio."),
    )
    config_version = models.PositiveIntegerField(
        _("Config Version"),
        default=1,
        help_text=_("Incremented on config changes to notify streaming pods to reload"),
    )
    thumbnail = models.ImageField(
        _("Thumbnail"),
        storage=get_public_storage,
        upload_to='stations/',
        blank=True,
        null=True,
    )
    thumbnail_url = models.URLField(_("Thumbnail URL"), blank=True, null=True)
    description = models.TextField(_("Description"), blank=True, null=True)
    description_action_title = models.TextField(_("Description Action Title"), blank=True, null=True)
    description_link = models.URLField(_("Description Link"), blank=True, null=True)
    rss_feed = models.URLField(_("RSS Feed"), blank=True, null=True)
    feature_latest_post = models.BooleanField(_("Feature Latest Post"), default=True, blank=True, null=True)
    facebook_page_id = models.TextField(_("Facebook Page ID"), blank=True, null=True)
    check_uptime = models.BooleanField(_("Check Uptime"), default=True)

    latest_station_uptime = models.ForeignKey('StationsUptime', verbose_name=_("Latest Station Uptime"), on_delete=models.SET_NULL, blank=True, null=True, related_name='latest_for_stations')
    latest_station_now_playing = models.ForeignKey('StationsNowPlaying', verbose_name=_("Latest Now Playing"), on_delete=models.SET_NULL, blank=True, null=True, related_name='latest_for_stations')

    groups = models.ManyToManyField(
        StationGroups,
        through='StationToStationGroup',
        related_name='stations',
        verbose_name=_("Groups")
    )

    visible_to_devices = models.ManyToManyField(
        'AppUsers',
        blank=True,
        db_table='station_visible_to_devices',
        related_name='private_stations',
        verbose_name=_("Visible to Devices"),
        help_text=_("Devices (matched by anonymous_id) allowed to see this station when it is not public."),
    )

    class Meta:
        managed = True
        verbose_name = _("station")
        verbose_name_plural = _("stations")
        db_table = 'stations'
        ordering = ('station_order', 'title',)

    def __str__(self):
        return f"{self.title}"

    @property
    def generate_hls_stream(self):
        return self.transcode_enabled

    @generate_hls_stream.setter
    def generate_hls_stream(self, value):
        self.transcode_enabled = value

    @property
    def why_no_live_pod(self) -> str:
        """'' when the stream controller runs the station's live-streaming pod, so live.radiocrestin.ro serves its
        player and HLS playlists; otherwise why not, in words. The controller starts one for each station of the
        public `stations` query (enabled, public, on some platform) with live transcoding on (streaming/controller.py):
        any other station's playlists there answer 404, and its page opens the website's, if it shows there
        (streaming/station_listing.py). StationStreamsQuerySet.playable says the same in SQL."""
        if not self.transcode_enabled:
            return _("Live transcoding is off.")
        if self.disabled:
            return _("The station is disabled.")
        if not self.is_public:
            return _("The station is private: the pods run for public stations only.")
        if not self.platforms:
            return _("The station shows on no platform.")
        return ''

    @property
    def has_live_pod(self) -> bool:
        return not self.why_no_live_pod

    def save(self, *args, **kwargs):
        self.order = round(self.station_order)
        # Playlist stations get their update API key on first save, so the
        # key already exists by the time an admin opens the station form.
        if self.station_type == StationKind.PLAYLIST and not self.playlist_api_key:
            self.playlist_api_key = secrets.token_urlsafe(32)
        super(Stations, self).save(*args, **kwargs)
        if self._names_a_logo_not_shown():
            self.thumbnail_url = self.thumbnail.url
            super(Stations, self).save(update_fields=['thumbnail_url'])

    def _names_a_logo_not_shown(self) -> bool:
        """The logo is a file of our bucket that thumbnail_url doesn't name yet. A logo
        missing from our bucket keeps the URL it has (services/station_logos.py)."""
        from ..services.station_logos import logo_is_stored

        return bool(self.thumbnail) and self.thumbnail_url != self.thumbnail.url and logo_is_stored(self)
