import 'package:flutter/foundation.dart';

/// Where a song's YouTube button leads: the song's own video when the API
/// names one (`youtube_url`), else YouTube's search for the song.
///
/// Every button that takes a song to YouTube builds its link here: the
/// phone's player and its song history, the Mac and Windows player, and
/// the Android TV's QR code in "Melodii recente".
@immutable
class SongYoutubeLink {
  /// The video at [youtubeUrl] when it is an https YouTube link, else the
  /// search for [searchQuery].
  factory SongYoutubeLink({
    required String? youtubeUrl,
    required String searchQuery,
  }) {
    final video = _videoUri(youtubeUrl);
    return video == null
        ? SongYoutubeLink._(_searchUri(searchQuery), isVideo: false)
        : SongYoutubeLink._(video, isVideo: true);
  }

  const SongYoutubeLink._(this.uri, {required this.isVideo});

  /// The link to open, or to show as a QR code.
  final Uri uri;

  /// Whether [uri] is the song's own video rather than a search.
  final bool isVideo;

  static const String searchLabel = 'Caută pe YouTube';
  static const String openLabel = 'Deschide pe YouTube';

  /// What a button that opens [uri] says.
  String get label => isVideo ? openLabel : searchLabel;

  /// The `youtube_link` analytics property: "video" or "search".
  String get analyticsKind => isVideo ? 'video' : 'search';

  /// "title artist", the search of a song's history row and of the TV.
  static String titleAndArtist({
    required String title,
    required String artist,
  }) =>
      [title, artist].where((part) => part.isNotEmpty).join(' ');

  static const _youtubeHosts = {
    'youtube.com',
    'www.youtube.com',
    'm.youtube.com',
    'music.youtube.com',
    'youtu.be',
  };

  /// [url] when it is an https link on YouTube; null otherwise.
  static Uri? _videoUri(String? url) {
    final uri = url == null ? null : Uri.tryParse(url.trim());
    if (uri == null || uri.scheme != 'https') return null;
    return _youtubeHosts.contains(uri.host) ? uri : null;
  }

  static Uri _searchUri(String query) =>
      Uri.https('www.youtube.com', '/results', {'search_query': query});
}
