/// A station the fake radio server publishes, and the streams it has.
class FakeStation {
  const FakeStation({
    required this.id,
    required this.slug,
    required this.title,
    this.hasHls = true,
    this.hasMp3 = true,
    this.youtubePlaylistId,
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

  bool get isPlaylist => youtubePlaylistId != null;

  String get songTitle => 'Song of $title';
  String get songArtist => 'Artist of $title';
}

/// The stations of every e2e run, in list order. Most real stations have
/// HLS with an MP3 fallback; a few have only MP3.
///
/// The tests play the first four. The rest fill the list to the size the
/// app trusts: it rejects a catalog of fewer than 10 stations as broken.
/// [all] are those the phone lists; the API also sends [carOnly] and
/// [elsewhere] ([published]), which their `platforms` keep off it.
abstract final class Stations {
  static const alpha = FakeStation(id: 9001, slug: 'e2e-alpha', title: 'E2E Alpha');
  static const beta = FakeStation(id: 9002, slug: 'e2e-beta', title: 'E2E Beta');
  static const gamma = FakeStation(
      id: 9003, slug: 'e2e-gamma', title: 'E2E Gamma', hasHls: false);
  static const delta = FakeStation(id: 9004, slug: 'e2e-delta', title: 'E2E Delta');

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

  /// Allowed on the phones (iPhone, Android), not in their cars.
  static const phoneOnly = FakeStation(
    id: 9012,
    slug: 'e2e-phone-only',
    title: 'E2E Phone Only',
    platforms: ['ios', 'android'],
  );

  /// Allowed only in the car (CarPlay, Android Auto), not on the phone.
  static const carOnly = FakeStation(
    id: 9014,
    slug: 'e2e-car-only',
    title: 'E2E Car Only',
    platforms: ['carplay', 'android_auto'],
  );

  /// Allowed only on the website and Apple TV: neither the phone nor the
  /// car shows it.
  static const elsewhere = FakeStation(
    id: 9015,
    slug: 'e2e-elsewhere',
    title: 'E2E Elsewhere',
    platforms: ['web', 'apple_tv'],
  );

  static final all = [
    alpha,
    beta,
    gamma,
    delta,
    for (var n = 5; n <= 11; n++)
      FakeStation(id: 9000 + n, slug: 'e2e-filler-$n', title: 'E2E Filler $n'),
    phoneOnly,
    youtubePlaylist,
  ];

  /// Every station the API sends: [all], then those the phone doesn't list.
  static final published = [...all, carOnly, elsewhere];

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

  String hlsUrl(FakeStation station) =>
      '$baseUrl/hls/${station.slug}/index.m3u8';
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
                {'slug': station.slug, 'playlist_items': _playlistItems(station)},
          ],
        },
      };

  List<Map<String, Object?>> _playlistItems(FakeStation station) => [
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
      ];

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
        'stream_url': station.hasMp3 ? mp3Url(station) : hlsUrl(station),
        'proxy_stream_url': null,
        'hls_stream_url': station.hasHls ? hlsUrl(station) : null,
        'hls_dvr_stream_url': null,
        'thumbnail_url': imageUrl(station.slug),
        'total_listeners': 12,
        'radio_crestin_listeners': 0,
        'description': 'The ${station.title} e2e test station.',
        'description_action_title': null,
        'description_link': null,
        'feature_latest_post': false,
        'facebook_page_id': null,
        'station_type': station.isPlaylist ? 'playlist' : 'radio',
        if (station.platforms case final platforms?) 'platforms': platforms,
        'station_streams': [
          if (station.hasHls) _stream(0, 'HLS', hlsUrl(station)),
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

  /// The song on air; [typed] as the stations list, which the app parses
  /// as GraphQL, carries it.
  Map<String, Object?> _nowPlaying(FakeStation station, {bool typed = true}) {
    Map<String, Object?> type(String name) =>
        typed ? {'__typename': name} : const {};
    return {
      ...type('StationNowPlayingType'),
      'id': station.id * 10,
      'timestamp': DateTime.now().toUtc().toIso8601String(),
      'song': {
        ...type('SongType'),
        'id': station.id * 100,
        'name': station.songTitle,
        'thumbnail_url': imageUrl('cover-${station.slug}'),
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
