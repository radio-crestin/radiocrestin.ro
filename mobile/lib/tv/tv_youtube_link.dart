/// YouTube links of the Android TV app: a song's search, opened on the
/// phone through a QR code.
abstract final class TvYoutubeLink {
  /// YouTube's search for a song, "title artist".
  static Uri search({required String title, required String artist}) {
    final query = [title, artist].where((s) => s.isNotEmpty).join(' ');
    return Uri.https('www.youtube.com', '/results', {'search_query': query});
  }
}
