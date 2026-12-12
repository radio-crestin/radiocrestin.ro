import 'live_video_hls.dart';

/// A station the fake radio server publishes, and the streams it has.
class FakeStation {
  const FakeStation({
    required this.id,
    required this.slug,
    required this.title,
    this.hasHls = true,
    this.hasMp3 = true,
    this.youtubePlaylistId,
    this.hasAudioItem = false,
    this.hasVideoItems = false,
    this.hasVideoItem = false,
    this.hasSong = true,
    this.isTv = false,
    this.songHasLyrics = false,
    this.hasHistory = false,
    this.audioGainDb = 0,
    this.playlistRefreshSeconds,
    this.platforms,
  });

  final int id;
  final String slug;
  final String title;

  /// Whether it streams HLS from the origin, tried first.
  final bool hasHls;

  /// Whether it streams MP3 from its own server, the fallback.
  final bool hasMp3;

  /// Set for a playlist station: its one item, a whole YouTube playlist.
  final String? youtubePlaylistId;

  /// Where it may show, as the API's `platforms` keys; null sends none, as
  /// an API from before them did, and it shows everywhere.
  final List<String>? platforms;

  /// Set for a playlist station whose items are two audio clips of
  /// [StationCatalog.audioItemLength]: finite HLS streams it can seek in.
  final bool hasAudioItem;

  /// Set for a playlist station whose items are two videos of
  /// [StationCatalog.videoItemLength] (VOD HLS with a picture and sound),
  /// then any [StationCatalog.extraVideoUrls].
  final bool hasVideoItems;
  /// False for a radio that names no song (no metadata): its now-playing
  /// has none.
  final bool hasSong;

  /// Set for a playlist station of two videos with WebVTT subtitles, both
  /// [StationCatalog.subtitledVideoMaster]: their picture, sound and
  /// subtitles come from Apple's bipbop sample on the internet.
  final bool hasVideoItem;

  /// A TV channel: the app plays its HLS stream in video mode, the picture
  /// in the full player (full screen on a TV). Its stream is a live video
  /// HLS, two variants of a small test picture and a quiet tone
  /// ([LiveVideoHls]).
  final bool isTv;

  /// Whether its song has lyrics ([StationCatalog.lyricsResponse]).
  final bool songHasLyrics;

  /// Whether it played songs before this one, [StationCatalog.historyDepth]
  /// back ([StationCatalog.historyResponse]).
  final bool hasHistory;

  /// Its loudness gain (`audio_gain_db`): the origin's HLS carries it, the
  /// app applies it to the MP3 stream.
  final double audioGainDb;

  /// How often the app fetches its playlist again while it plays
  /// (`playlist_refresh_seconds`); null for the app's default.
  final int? playlistRefreshSeconds;

  bool get isPlaylist =>
      youtubePlaylistId != null ||
      hasAudioItem ||
      hasVideoItems ||
      hasVideoItem;

  int get songId => id * 100;

  /// The ids of its audio clips ([hasAudioItem]), first and second, and of
  /// the one a test adds ([StationCatalog.addPlaylistItem]).
  int get audioItemId => id * 10 + 2;
  int get secondAudioItemId => id * 10 + 3;
  int get addedAudioItemId => id * 10 + 4;

  /// The ids of its videos ([hasVideoItems], or the subtitled ones of
  /// [hasVideoItem]), first and second.
  int get videoItemId => id * 10 + 5;
  int get secondVideoItemId => id * 10 + 6;
  String get songTitle => 'Song of $title';
  String get songArtist => 'Artist of $title';
}

/// The stations of every e2e run, in list order. Most real stations have
/// HLS with an MP3 fallback; a few have only MP3.
///
/// The tests play the first four. The rest fill the list to the size the
/// app trusts: it rejects a catalog of fewer than 10 stations as broken.
/// [all] are those the phone lists; the API also sends [elsewhere]
/// ([published]), which its `platforms` keep off it.
abstract final class Stations {
  /// Allowed on the phones (iPhone, Android) only.
  static const phoneOnly = FakeStation(
    id: 9031,
    slug: 'e2e-phone-only',
    title: 'E2E Phone Only',
    platforms: ['ios', 'android'],
  );

  /// Allowed only on the website and Apple TV: the phone, and so its car,
  /// don't show it.
  static const elsewhere = FakeStation(
    id: 9032,
    slug: 'e2e-elsewhere',
    title: 'E2E Elsewhere',
    platforms: ['web', 'apple_tv'],
  );

  /// A loud station, turned down by 6 dB.
  static const alpha = FakeStation(
      id: 9001, slug: 'e2e-alpha', title: 'E2E Alpha', audioGainDb: -6);
  static const beta = FakeStation(
      id: 9002, slug: 'e2e-beta', title: 'E2E Beta', songHasLyrics: true);

  /// A quiet station, turned up by 4 dB.
  static const gamma = FakeStation(
      id: 9003,
      slug: 'e2e-gamma',
      title: 'E2E Gamma',
      hasHls: false,
      audioGainDb: 4);
  static const delta = FakeStation(
      id: 9004, slug: 'e2e-delta', title: 'E2E Delta', hasHistory: true);

  /// A playlist station whose only item is a real, public YouTube playlist:
  /// the YouTube player itself can't be faked.
  static const youtubePlaylist = FakeStation(
    id: 9013,
    slug: 'e2e-youtube-playlist',
    title: 'E2E YouTube Playlist',
    hasHls: false,
    hasMp3: false,
    youtubePlaylistId: 'PLNc6Yf0WBybl9EfntZafveKMipp8aPq9Y',
  );

  /// A playlist station whose one item is an audio clip, as a sermon or an
  /// album track: its progress bar can be scrubbed. The app fetches its
  /// playlist again every 5 s while it plays, as the backend asks.
  static const audioPlaylist = FakeStation(
    id: 9014,
    slug: 'e2e-audio-playlist',
    title: 'E2E Audio Playlist',
    hasHls: false,
    hasMp3: false,
    hasAudioItem: true,
    playlistRefreshSeconds: 5,
  );

  /// A playlist station of two videos with English WebVTT subtitles,
  /// Apple's bipbop sample as the backend's "Test: Subtitrări HLS (Dev)"
  /// plays it. Its tests need the internet.
  static const subtitlesVideo = FakeStation(
    id: 9017,
    slug: 'e2e-subtitles-video',
    title: 'E2E Subtitles Video',
    hasHls: false,
    hasMp3: false,
    hasVideoItem: true,
  );

  /// A radio that names no song, as a station without metadata.
  static const noSong = FakeStation(
      id: 9019, slug: 'e2e-no-song', title: 'E2E No Song', hasSong: false);

  /// Two TV channels one after the other, after the last filler: the
  /// channel keys go from one video to the next, and back to a radio.
  static const tvOne = FakeStation(
      id: 9015, slug: 'e2e-tv-one', title: 'E2E TV One', isTv: true);
  static const tvTwo = FakeStation(
      id: 9016, slug: 'e2e-tv-two', title: 'E2E TV Two', isTv: true);

  /// A playlist station of two videos, as a church's recorded services.
  static const videoPlaylist = FakeStation(
    id: 9018,
    slug: 'e2e-video-playlist',
    title: 'E2E Video Playlist',
    hasHls: false,
    hasMp3: false,
    hasVideoItems: true,
  );

  static final lastFiller = bySlug('e2e-filler-12');

  static final all = [
    alpha,
    beta,
    gamma,
    delta,
    for (var n = 5; n <= 12; n++)
      FakeStation(id: 9000 + n, slug: 'e2e-filler-$n', title: 'E2E Filler $n'),
    tvOne,
    tvTwo,
    youtubePlaylist,
    audioPlaylist,
    subtitlesVideo,
    videoPlaylist,
    noSong,
    phoneOnly,
  ];

  /// Every station the API sends: [all], then those the phone doesn't list.
  static final published = [...all, elsewhere];

  static FakeStation bySlug(String slug) =>
      published.firstWhere((station) => station.slug == slug);
}

/// The REST API's JSON for [stations], with stream and image URLs on
/// [baseUrl] (the fake server), shaped as `api.radiocrestin.ro` answers.
class StationCatalog {
  StationCatalog(this.baseUrl, [List<FakeStation>? stations])
      : stations = stations ?? Stations.published;

  final String baseUrl;
  final List<FakeStation> stations;

  /// Items a test added to a station's playlist, by slug, newest first.
  final Map<String, List<Map<String, Object?>>> _addedItems = {};

  /// Adds an audio clip titled [title] at the top of [station]'s playlist,
  /// as an editor publishing a new sermon: the API lists it from now on.
  void addPlaylistItem(FakeStation station, String title) =>
      _addedItems.putIfAbsent(station.slug, () => []).insert(0, {
        '__typename': 'StationPlaylistItemType',
        'id': station.addedAudioItemId,
        'order': 2,
        'type': 'audio',
        'url': '${audioItemUrl(station)}?item=3',
        'title': title,
        'thumbnail_url': null,
        'duration_seconds': audioItemLength.inSeconds,
      });

  /// Back to the playlists every station starts with.
  void resetPlaylists() => _addedItems.clear();

  /// The songs' version: another one has every station play another song
  /// (the next id), its picture at a new address (`?v=2`), not downloaded
  /// yet. The app takes a song's picture with the song.
  int songVersion = 1;

  /// The id of the song [station] plays now.
  int songIdNow(FakeStation station) => station.songId + songVersion - 1;

  /// [station]'s song's picture now.
  String coverUrl(FakeStation station) {
    final url = imageUrl('cover-${station.slug}');
    return songVersion == 1 ? url : '$url?v=$songVersion';
  }

  /// The stations whose song the API leaves out, by slug.
  final Set<String> _songless = {};

  /// Leaves [station]'s song out of what the API answers from now on, as
  /// for a station that sends no song metadata.
  void dropSong(FakeStation station) => _songless.add(station.slug);

  /// Puts [station]'s song back in what the API answers.
  void restoreSong(FakeStation station) => _songless.remove(station.slug);

  /// Back to a song on every station.
  void resetSongs() => _songless.clear();

  String hlsUrl(FakeStation station) =>
      '$baseUrl/hls/${station.slug}/index.m3u8';

  /// A TV channel's live video ([LiveVideoHls.master]).
  String videoUrl(FakeStation station) =>
      '$baseUrl/hls/${station.slug}/${LiveVideoHls.masterFile}';

  /// The stream a station lists as its HLS: a TV channel's is a video.
  String _hlsStreamUrl(FakeStation station) =>
      station.isTv ? videoUrl(station) : hlsUrl(station);

  /// A playlist station's video [item] (1 or 2): a VOD video HLS.
  String videoItemUrl(FakeStation station, int item) =>
      '$baseUrl/hls/${station.slug}/${LiveVideoHls.vodMasterFile}?item=$item';

  /// How long a video item lasts.
  static final videoItemLength =
      LiveVideoHls.segmentDuration * LiveVideoHls.vodSegments;

  /// Video items on the internet the video playlist also lists, to measure
  /// how fast real streams start: `--dart-define=E2E_EXTRA_VIDEO_URLS=` a
  /// comma-separated list. None in a normal run, which stays offline.
  static final extraVideoUrls = const String.fromEnvironment(
          'E2E_EXTRA_VIDEO_URLS')
      .split(',')
      .where((url) => url.isNotEmpty)
      .toList();

  /// The subtitled video's master playlist ([subtitledVideoMaster]).
  String get subtitledVideoUrl => '$baseUrl/video/subtitled/master.m3u8';

  static const _bipbop = 'https://devstreaming-cdn.apple.com/videos/'
      'streaming/examples/img_bipbop_adv_example_fmp4';

  /// Apple's bipbop sample narrowed to its smallest picture (480×270), its
  /// stereo sound and its English WebVTT subtitles: the whole master's
  /// 1080p, 60 fps variants don't decode in time on an emulator.
  static const subtitledVideoMaster = '''#EXTM3U
#EXT-X-VERSION:6
#EXT-X-INDEPENDENT-SEGMENTS
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="aud1",LANGUAGE="en",NAME="English",AUTOSELECT=YES,DEFAULT=YES,CHANNELS="2",URI="$_bipbop/a1/prog_index.m3u8"
#EXT-X-MEDIA:TYPE=SUBTITLES,GROUP-ID="sub1",LANGUAGE="en",NAME="English",AUTOSELECT=YES,DEFAULT=NO,FORCED=NO,URI="$_bipbop/s1/en/prog_index.m3u8"
#EXT-X-STREAM-INF:BANDWIDTH=541052,CODECS="avc1.640015,mp4a.40.2",RESOLUTION=480x270,FRAME-RATE=30.000,AUDIO="aud1",SUBTITLES="sub1"
$_bipbop/v2/prog_index.m3u8
''';

  /// A playlist's audio clip: a finite HLS stream of the station's
  /// segments ([LiveHlsStream.vodPlaylist]).
  String audioItemUrl(FakeStation station) =>
      '$baseUrl/hls/${station.slug}/vod.m3u8';

  /// How long the audio clip of a playlist station lasts: 50 segments.
  static const audioItemLength = Duration(seconds: 300);
  String mp3Url(FakeStation station) => '$baseUrl/mp3/${station.slug}.mp3';
  String imageUrl(String name) => '$baseUrl/images/$name.png';

  /// `GET /api/v1/stations`.
  Map<String, Object?> stationsResponse() => {
        'data': {
          '__typename': 'queryRoot',
          'stations': [
            for (final (index, station) in stations.indexed)
              _station(station, index),
          ],
          'station_groups': [
            {
              '__typename': 'StationGroupType',
              'id': 1,
              'name': 'Toate',
              'order': -1,
              'slug': 'radio',
              'station_to_station_groups': [
                for (final station in stations)
                  {
                    '__typename': 'StationToStationGroupType',
                    'station_id': station.id,
                    'order': 0,
                  },
              ],
            },
          ],
        },
      };

  /// `GET /api/v1/station-playlist?station_slug=<slug>`.
  Map<String, Object?> stationPlaylistResponse(String? slug) => {
        'data': {
          'stations': [
            for (final station in stations)
              if (station.slug == slug)
                {
                  'slug': station.slug,
                  'playlist_items': _playlistItems(station)
                },
          ],
        },
      };

  List<Map<String, Object?>> _playlistItems(FakeStation station) => [
        ...?_addedItems[station.slug],
        if (station.youtubePlaylistId case final listId?)
          {
            '__typename': 'StationPlaylistItemType',
            'id': station.id * 10 + 1,
            'order': 0,
            'type': 'youtube_playlist',
            'url': 'https://www.youtube.com/playlist?list=$listId',
            'title': '${station.title} videos',
            'thumbnail_url': null,
            'duration_seconds': null,
          },
        if (station.hasVideoItem)
          for (final (n, id) in [
            station.videoItemId,
            station.secondVideoItemId,
          ].indexed)
            {
              '__typename': 'StationPlaylistItemType',
              'id': id,
              'order': n,
              'type': 'video',
              'url': n == 0 ? subtitledVideoUrl : '$subtitledVideoUrl?item=2',
              'title': '${station.title} clip${n == 0 ? '' : ' 2'}',
              'thumbnail_url': null,
              'duration_seconds': null,
            },
        if (station.hasAudioItem)
          {
            '__typename': 'StationPlaylistItemType',
            'id': station.audioItemId,
            'order': 0,
            'type': 'audio',
            'url': audioItemUrl(station),
            'title': '${station.title} sermon',
            'thumbnail_url': null,
            'duration_seconds': audioItemLength.inSeconds,
          },
        if (station.hasVideoItems) ...[
          for (final (n, id) in [
            station.videoItemId,
            station.secondVideoItemId,
          ].indexed)
            _videoItem(id, n, videoItemUrl(station, n + 1),
                '${station.title} video ${n + 1}'),
          for (final (n, url) in extraVideoUrls.indexed)
            _videoItem(station.id * 100 + n, 2 + n, url, 'Extra video $n'),
        ],
        if (station.hasAudioItem)
          {
            '__typename': 'StationPlaylistItemType',
            'id': station.secondAudioItemId,
            'order': 1,
            'type': 'audio',
            'url': '${audioItemUrl(station)}?item=2',
            'title': '${station.title} second sermon',
            'thumbnail_url': null,
            'duration_seconds': audioItemLength.inSeconds,
          },
      ];

  Map<String, Object?> _videoItem(int id, int order, String url, String title) =>
      {
        '__typename': 'StationPlaylistItemType',
        'id': id,
        'order': order,
        'type': 'video',
        'url': url,
        'title': title,
        'thumbnail_url': null,
        'duration_seconds': videoItemLength.inSeconds,
      };

  /// `GET /api/v1/stations-metadata`.
  Map<String, Object?> metadataResponse() => {
        'data': {
          'stations_metadata': [
            for (final station in stations)
              {
                'id': station.id,
                'slug': station.slug,
                'title': station.title,
                'uptime': _uptime(),
                'now_playing': {
                  ..._nowPlaying(station, typed: false),
                  'listeners': 12,
                },
              },
          ],
        },
      };

  /// The synced lines of the songs with lyrics: one every 4 s from the
  /// song's start, long enough for any test.
  static List<String> lyricLines(FakeStation station) =>
      [for (var n = 1; n <= 60; n++) '${station.title} line $n'];

  /// The background pictures of the season, in two batches walked in that
  /// order: ids 1 to 3, then 11 to 13. Any hour, so day and night show
  /// the same ones.
  static const pictureBatches = [
    [1, 2, 3],
    [11, 12, 13],
  ];

  /// The order the backend gives the walk, sent back with its next batch.
  static const pictureSeed = '2026120812';

  /// `GET /api/v1/background-images/`: with `season` or `batch`, the
  /// batch asked for, as the backend answers it (one walk: 0, 1, then 0
  /// again); without them, every picture.
  Map<String, Object?> backgroundImagesResponse(Map<String, String> query) {
    Map<String, Object?> picture(int id) => {
          'id': id,
          'url': imageUrl('picture-$id'),
          'description': 'Picture $id',
          'photographer': 'Photographer $id',
          'source_url': '',
          'time_of_day': 'any',
          'season': 'any',
          'categories': <String>[],
        };
    if (!query.containsKey('season') && !query.containsKey('batch')) {
      return {
        'images': [for (final ids in pictureBatches) ...ids.map(picture)],
      };
    }
    final number = (int.tryParse(query['batch'] ?? '') ?? 0) %
        pictureBatches.length;
    return {
      'images': pictureBatches[number].map(picture).toList(),
      'season': 'winter',
      'batch': number,
      'next_batch': (number + 1) % pictureBatches.length,
      'batches': pictureBatches.length,
      'total': 6,
      'seed': pictureSeed,
    };
  }

  /// `GET /api/v1/songs/<id>/lyrics/`, as the backend answers it; null for
  /// a song the catalog doesn't have.
  Map<String, Object?>? lyricsResponse(int songId) {
    final station = stations.where((s) => s.songId == songId).firstOrNull;
    if (station == null) return null;
    final lines = station.songHasLyrics ? lyricLines(station) : null;
    return {
      'id': songId,
      'lyrics': lines?.join('\n'),
      'synced': [
        for (final (n, text) in (lines ?? const <String>[]).indexed)
          {'time': n * 4.0, 'text': text},
      ],
      'source': lines == null ? null : 'manual',
    };
  }

  /// How far back a station with [FakeStation.hasHistory] played songs.
  static const historyDepth = Duration(hours: 5);

  /// One song every 4 minutes, the newest 10 minutes ago.
  static const historyStep = Duration(minutes: 4);

  /// A history song's name: it carries its start, so a test reads how old
  /// a row is.
  static String historySongName(int startSeconds) => 'History $startSeconds';

  /// The own YouTube video of the history song that started at
  /// [startSeconds], or null: every other song has one, so the list shows
  /// both kinds side by side.
  static String? historySongVideo(int startSeconds) =>
      (startSeconds ~/ historyStep.inSeconds).isEven
          ? 'https://www.youtube.com/watch?v=e2e'
              '${(startSeconds % 100000000).toString().padLeft(8, '0')}'
          : null;

  /// When the song named [name] started ([historySongName]).
  static DateTime? historySongStart(String name) {
    final seconds = int.tryParse(name.split(' ').elementAtOrNull(1) ?? '');
    return seconds == null
        ? null
        : DateTime.fromMillisecondsSinceEpoch(seconds * 1000);
  }

  /// `GET /api/v1/stations-metadata-history`: the songs between [from] and
  /// [to] (Unix seconds; the last hour when missing), as the API answers
  /// it. Only stations with [FakeStation.hasHistory] have any; the others
  /// get `null`, the API's answer to an error.
  Map<String, Object?> historyResponse(String? slug, int? from, int? to) {
    final station = stations.where((s) => s.slug == slug).firstOrNull;
    if (station == null || !station.hasHistory) {
      return {
        'data': {'stations_metadata_history': null},
      };
    }
    final now = DateTime.now().millisecondsSinceEpoch ~/ 1000;
    final end = to ?? now;
    final start = from ?? end - 3600;
    final step = historyStep.inSeconds;
    final newest = now - 600;
    final oldest = now - historyDepth.inSeconds;
    final history = [
      for (var t = (start + step - 1) ~/ step * step; t < end; t += step)
        if (t <= newest && t >= oldest) _historyRow(station, t),
    ].reversed.toList();
    return {
      'data': {
        'stations_metadata_history': {
          'station_id': station.id,
          'station_slug': station.slug,
          'station_title': station.title,
          'from_timestamp': start,
          'to_timestamp': end,
          'count': history.length,
          'history': history,
        },
      },
    };
  }

  Map<String, Object?> _historyRow(FakeStation station, int seconds) => {
        'timestamp': DateTime.fromMillisecondsSinceEpoch(seconds * 1000)
            .toUtc()
            .toIso8601String(),
        'listeners': 3,
        'song': {
          'id': seconds,
          'name': historySongName(seconds),
          'thumbnail_url': null,
          'youtube_url': historySongVideo(seconds),
          'artist': {
            'id': station.id * 1000 + 1,
            'name': 'History artist',
            'thumbnail_url': null,
          },
        },
      };

  /// `GET /api/v1/share-links/<device id>/`.
  Map<String, Object?> shareLinkResponse(String deviceId) => {
        'data': {
          'get_share_link': {
            '__typename': 'GetShareLinkResponse',
            'anonymous_id': deviceId,
            'message': 'Share link retrieved successfully',
            'success': true,
            'share_link': {
              '__typename': 'ShareLinkType',
              'visit_count': 0,
              'url': 'https://example.com/share/e2e',
              'share_id': 'e2e',
              'is_active': true,
              'created_at': DateTime.now().toUtc().toIso8601String(),
              'share_message': 'Listen with me: {url}',
              'share_section_message': 'Share the app with your friends.',
              'share_section_title': 'Share',
            },
          },
        },
      };

  Map<String, Object?> _station(FakeStation station, int order) => {
        '__typename': 'StationType',
        'id': station.id,
        'slug': station.slug,
        'order': order,
        'title': station.title,
        'website': 'https://example.com/${station.slug}',
        'email': '${station.slug}@example.com',
        'stream_url':
            station.hasMp3 ? mp3Url(station) : _hlsStreamUrl(station),
        'proxy_stream_url': null,
        'hls_stream_url': station.hasHls ? _hlsStreamUrl(station) : null,
        'hls_dvr_stream_url': null,
        'audio_gain_db': station.audioGainDb,
        'thumbnail_url': imageUrl(station.slug),
        'total_listeners': 12,
        'radio_crestin_listeners': 0,
        'description': 'The ${station.title} e2e test station.',
        'description_action_title': null,
        'description_link': null,
        'feature_latest_post': false,
        'facebook_page_id': null,
        'station_type': station.isTv
            ? 'tv'
            : station.isPlaylist
                ? 'playlist'
                : 'radio',
        'playlist_refresh_seconds': station.playlistRefreshSeconds,
        if (station.platforms case final platforms?) 'platforms': platforms,
        'station_streams': [
          if (station.hasHls) _stream(0, 'HLS', _hlsStreamUrl(station)),
          if (station.hasMp3) _stream(1, 'direct_stream', mp3Url(station)),
        ],
        'playlist_items': _playlistItems(station),
        'posts': <Object>[],
        'uptime': {'__typename': 'StationUptimeType', ..._uptime()},
        'now_playing': _nowPlaying(station),
        'reviews': <Object>[],
        'reviews_stats': {
          '__typename': 'ReviewsStatsType',
          'number_of_reviews': 0,
          'average_rating': 0,
        },
      };

  Map<String, Object?> _stream(int order, String type, String url) => {
        '__typename': 'StationStreamType',
        'order': order,
        'type': type,
        'stream_url': url,
      };

  Map<String, Object?> _uptime() => {
        'is_up': true,
        'latency_ms': 120,
        'timestamp': DateTime.now().toUtc().toIso8601String(),
      };

  /// The song on air, none for a station [dropSong] left without; [typed]
  /// as the stations list, which the app parses as GraphQL, carries it.
  Map<String, Object?> _nowPlaying(FakeStation station, {bool typed = true}) {
    Map<String, Object?> type(String name) =>
        typed ? {'__typename': name} : const {};
    return {
      ...type('StationNowPlayingType'),
      'id': station.id * 10,
      'timestamp': DateTime.now().toUtc().toIso8601String(),
      'song': !station.hasSong || _songless.contains(station.slug)
          ? null
          : {
              ...type('SongType'),
              'id': songIdNow(station),
              'name': station.songTitle,
              'thumbnail_url': coverUrl(station),
              'has_lyrics': station.songHasLyrics,
              'artist': {
                ...type('ArtistType'),
                'id': station.id * 1000,
                'name': station.songArtist,
                'thumbnail_url': null,
              },
            },
    };
  }
}
