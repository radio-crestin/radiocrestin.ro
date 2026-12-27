
import 'package:audio_service/audio_service.dart';
import 'package:flutter/cupertino.dart';
import 'package:get_it/get_it.dart';

import '../queries/getStations.graphql.dart';
import '../services/image_cache_service.dart';
import '../utils.dart';
import 'playlist_item.dart';
import 'station_platform.dart';

/// The playback kind of a station.
///
/// Mirrors the backend `station_type` wire value. Old cached payloads may omit
/// it entirely, in which case the station is treated as a [radio] stream.
enum StationMediaType {
  radio,
  tv,
  playlist;

  /// Parses a raw wire value case-insensitively, defaulting to [radio].
  ///
  /// Missing, null or unknown values fall back to [radio] so legacy caches and
  /// the bundled fallback asset keep working.
  static StationMediaType parse(String? value) {
    switch (value?.trim().toLowerCase()) {
      case 'tv':
        return StationMediaType.tv;
      case 'playlist':
        return StationMediaType.playlist;
      case 'radio':
      default:
        return StationMediaType.radio;
    }
  }
}

class Station {
  Query$GetStations$stations rawStationData;

  /// Aggregated review stats from REST API (reviews_stats field).
  /// These are separate from rawStationData.reviews because the REST endpoint
  /// returns pre-computed stats while the GraphQL reviews array may be empty.
  double _averageRating;
  int _numberOfReviews;

  Station({
    required this.rawStationData,
    double averageRating = 0,
    int numberOfReviews = 0,
  })  : _averageRating = averageRating,
        _numberOfReviews = numberOfReviews;

  get id => rawStationData.id;
  get slug => rawStationData.slug;
  get title => rawStationData.title;
  get order => rawStationData.order;
  get stationStreams => rawStationData.station_streams;
  get totalListeners => rawStationData.total_listeners;
  String? get thumbnailUrl => rawStationData.thumbnail_url;
  String get displayTitle => rawStationData.title;
  String get displaySubtitle => Utils.getCurrentPlayedSongTitle(rawStationData);
  String get artist => Utils.getCurrentPlayedSongTitle(rawStationData);
  /// Raw availability signal, tri-state: `true` = confirmed up, `false` =
  /// confirmed down, `null` = unknown (backend omitted `uptime` — old cache,
  /// bundled fallback asset, or the stream was never probed).
  bool? get isUpOrNull => rawStationData.uptime?.is_up;

  /// Whether the station should be treated as available.
  ///
  /// Unknown availability counts as available: a missing `uptime` means "not
  /// probed yet", not "down", so we never warn or dim on absence — only an
  /// explicit `is_up == false` marks a station as down (see [isDown]).
  bool get isUp => isUpOrNull ?? true;

  /// Whether the backend explicitly reports the stream as down. Drives the
  /// "possibly unavailable" warning; unknown and up both return false.
  bool get isDown => isUpOrNull == false;
  int get songId => rawStationData.now_playing?.song?.id ?? -1;
  String get songTitle => rawStationData.now_playing?.song?.name ?? "";
  String get songArtist => rawStationData.now_playing?.song?.artist?.name ?? "";

  /// The song a share of the station sends with it: the one heard, as
  /// [songId]. Null without a song, or when the station names itself in
  /// place of one: the station alone is shared then.
  int? get shareableSongId {
    final song = songTitle.trim();
    final namesItself =
        song.toLowerCase() == rawStationData.title.trim().toLowerCase();
    return songId > 0 && song.isNotEmpty && !namesItself ? songId : null;
  }

  /// Whether the song has lyrics (`/songs/<id>/lyrics/`); false when the
  /// API doesn't say.
  bool get songHasLyrics =>
      rawStationData.now_playing?.song?.has_lyrics ?? false;

  /// The song's moods' slugs ("craciun"), which the TV's background
  /// pictures follow; empty when the API doesn't say.
  List<String> get songCategories =>
      rawStationData.now_playing?.song?.categories ?? const [];

  /// The song's own YouTube video (`youtube_url`, a watch link); null for
  /// most songs, whose YouTube button searches for them instead.
  String? get songYoutubeUrl => rawStationData.now_playing?.song?.youtube_url;

  /// When the song started on the station's broadcast timeline; null when
  /// unknown.
  DateTime? get songStartedAt {
    final timestamp = rawStationData.now_playing?.timestamp;
    return timestamp == null ? null : DateTime.tryParse(timestamp)?.toUtc();
  }

  /// When the song's recording, as the lyrics worker found it, started on
  /// the broadcast timeline: measured by matching the station's audio to
  /// it, a little after the song starts; null until then.
  DateTime? get recordingStartedAt {
    final timestamp = rawStationData.now_playing?.recording_started_at;
    return timestamp == null ? null : DateTime.tryParse(timestamp)?.toUtc();
  }

  /// Seconds of that recording the station plays each second (1.008 when
  /// our copy runs 0.8% slow); 1 until measured, or when out of the range
  /// a copy's speed can be off by.
  double get recordingRate {
    final rate = rawStationData.now_playing?.recording_rate;
    return rate != null && rate >= 0.95 && rate <= 1.05 ? rate : 1;
  }

  /// The song as the station's row shows it, "Title - Artist", or empty
  /// without a title.
  String get songLine => songTitle.isEmpty
      ? ''
      : songArtist.isEmpty
          ? songTitle
          : '$songTitle - $songArtist';

  /// Whether the station names the song it plays.
  bool get namesSong => songTitle.trim().isNotEmpty;

  /// The song's title where the phone shows what the station plays, or
  /// the station's own name when it names no song.
  ///
  /// One rule for every place that shows a station playing (the full and
  /// mini player, its row, the lock screen, the car, the Home Screen
  /// widgets, a Chromecast): the song's line is never blank nor a
  /// placeholder, so a station without song metadata keeps the layout it
  /// has with a song, and nothing moves when a song starts or ends.
  String get songTitleOrStationName => _songOrStationName(songTitle);

  /// [songLine] ("Title - Artist"), or the station's name without a song;
  /// see [songTitleOrStationName].
  String get songLineOrStationName => _songOrStationName(songLine);

  /// [displaySubtitle] ("Title • Artist"), or the station's name without a
  /// song; see [songTitleOrStationName].
  String get displaySubtitleOrStationName =>
      _songOrStationName(displaySubtitle);

  String _songOrStationName(String song) => namesSong ? song : displayTitle;

  /// Playback kind of the station, defaulting to [StationMediaType.radio] when
  /// the backend omits `station_type` (old caches / fallback asset).
  StationMediaType get stationType =>
      StationMediaType.parse(rawStationData.station_type);

  /// The 1-hour DVR (timeshift) HLS playlist URL, or null when the station has
  /// no DVR variant.
  ///
  /// Data-layer only: DVR/timeshift playback is intentionally NOT implemented
  /// client-side yet, so nothing consumes this today — it is decoded and kept
  /// for a future feature. The value is trusted verbatim (never derived from
  /// [rawStationData.hls_stream_url]); old caches omit the field and yield null.
  String? get dvrStreamUrl {
    final url = rawStationData.hls_dvr_stream_url;
    if (url == null || url.isEmpty) return null;
    return url;
  }

  /// Whether the preferred stream (lowest `order`) is HLS, which the player
  /// starts a seek offset behind live; a direct stream plays live.
  bool get prefersHls {
    final streams = rawStationData.station_streams;
    if (streams.isEmpty) return false;
    return streams.reduce((a, b) => b.order < a.order ? b : a).type == 'HLS';
  }

  /// The station's loudness gain in dB (`audio_gain_db`, to about -16
  /// LUFS), which the app applies to the streams that don't carry it
  /// already (`StationGain`); null before the API sent it.
  double? get audioGainDb => rawStationData.audio_gain_db;

  /// How often a playlist station's items are fetched again while it plays
  /// or its page is open (`playlist_refresh_seconds`, set in the admin);
  /// null without one, when the list refreshes only while its page shows.
  Duration? get playlistRefreshInterval {
    final seconds = rawStationData.playlist_refresh_seconds;
    if (seconds == null || seconds <= 0) return null;
    return Duration(seconds: seconds);
  }

  /// The [StationPlatform.key]s of the platforms the station may show on;
  /// null when the API doesn't say (an older API, the private stations, the
  /// bundled list), which means everywhere.
  List<String>? get platforms => rawStationData.platforms;

  /// Whether the station may show on [platform]. An empty [platforms] means
  /// nowhere (the API leaves such a station out of its lists).
  bool isShownOn(StationPlatform platform) =>
      platforms?.contains(platform.key) ?? true;

  /// Whether this station is a live TV channel.
  bool get isTv => stationType == StationMediaType.tv;

  /// Whether this station is an on-demand playlist.
  bool get isPlaylist => stationType == StationMediaType.playlist;

  /// Ordered playlist entries for this station.
  ///
  /// Returns an empty list when the station has no playlist (or the field is
  /// absent). Order is preserved exactly as returned by the API.
  List<PlaylistItem> get playlistItems {
    final items = rawStationData.playlist_items;
    if (items == null || items.isEmpty) return const [];
    return items.map(PlaylistItem.fromRaw).toList(growable: false);
  }

  /// The position of the playlist item [itemId] in [playlistItems]; 0 for
  /// none, or one the playlist no longer has.
  int playlistIndexOf(int? itemId) {
    if (itemId == null) return 0;
    final index = playlistItems.indexWhere((item) => item.id == itemId);
    return index < 0 ? 0 : index;
  }

  ImageCacheService? get _imageCacheService {
    try {
      return GetIt.instance<ImageCacheService>();
    } catch (_) {
      return null;
    }
  }

  /// Cached path for the station's base thumbnail (stable URL).
  String? get cachedThumbnailPath {
    final url = rawStationData.thumbnail_url;
    if (url == null || url.isEmpty) return null;
    return _imageCacheService?.getCachedPath(url);
  }

  /// Cached path for the display thumbnail (song thumbnail if playing, else station thumbnail).
  String? get cachedArtPath {
    final displayUrl = Utils.getStationThumbnailUrl(rawStationData);
    if (displayUrl.isEmpty) return null;
    return _imageCacheService?.getCachedPath(displayUrl);
  }

  Uri get artUri {
    final cachedPath = cachedArtPath;
    if (cachedPath != null) {
      return Uri.file(cachedPath);
    }
    return Uri.parse(Utils.getStationThumbnailUrl(rawStationData));
  }

  Widget get thumbnail => displayThumbnail();

  /// The station's own logo, never the song's artwork: for where the
  /// station stands for itself rather than for what it plays, like the
  /// list of hidden stations.
  Widget get logo => Utils.displayImage(
        Utils.getStationLogoUrl(rawStationData),
        fallbackImageUrl: rawStationData.thumbnail_url,
        cache: true,
        cachedFilePath: cachedThumbnailPath,
      );

  /// The current artwork: the song's when it has one, else the station logo.
  ///
  /// [sourceWidth] asks the image CDN for that many pixels instead of the
  /// API's 250, for artwork shown large; the 250px copy, usually already
  /// cached by the station list, shows until the sharper one arrives.
  Widget displayThumbnail({int? cacheWidth, int? sourceWidth}) {
    final hasSongThumbnail = rawStationData.now_playing?.song?.thumbnail_url != null;
    final url = Utils.getStationThumbnailUrl(rawStationData);
    // Keyed by station: a new song keeps the artwork on screen until the
    // next one arrives, but another station (next, previous) starts afresh
    // instead of showing the previous station's artwork while its own loads.
    return KeyedSubtree(
      key: ValueKey(rawStationData.id),
      child: Utils.displayImage(
        sourceWidth == null ? url : Utils.withCdnWidth(url, sourceWidth),
        fallbackImageUrl: rawStationData.thumbnail_url,
        loadingImageUrl: sourceWidth == null ? null : url,
        cache: true,
        cachedFilePath: cachedArtPath,
        cacheWidth: cacheWidth,
        // Song thumbnails expire after 10 minutes; station logos cached permanently
        cacheMaxAge: hasSongThumbnail ? const Duration(minutes: 10) : null,
      ),
    );
  }

  /// Average star rating from reviews_stats (REST API pre-computed).
  /// Falls back to computing from individual reviews if stats aren't available.
  double get averageRating {
    if (_averageRating > 0) return _averageRating;
    final reviews = rawStationData.reviews;
    if (reviews.isEmpty) return 0;
    final sum = reviews.fold<int>(0, (s, r) => s + r.stars);
    return sum / reviews.length;
  }

  /// Number of reviews from reviews_stats (REST API pre-computed).
  int get reviewCount {
    if (_numberOfReviews > 0) return _numberOfReviews;
    return rawStationData.reviews.length;
  }

  MediaItem get mediaItem {
    return MediaItem(
      id: Utils.getStationStreamUrls(rawStationData).firstOrNull ?? "",
      title: rawStationData.title,
      displayTitle: displayTitle,
      displaySubtitle: displaySubtitle,
      artist: artist,
      duration: null,
      artUri: artUri,
      isLive: true,
      extras: {
        "station_id": rawStationData.id,
        "station_slug": rawStationData.slug,
        "station_title": rawStationData.title,
        "station_type": stationType.name,
        "song_id": songId,
        "song_title": songTitle,
        "song_artist": songArtist,
        "total_listeners": rawStationData.total_listeners,
        "station_is_up": isUp,
        "station_thumbnail_url": rawStationData.thumbnail_url,
        "station_streams": Utils.getStationStreamObjects(rawStationData),
      },
    );
  }

}
