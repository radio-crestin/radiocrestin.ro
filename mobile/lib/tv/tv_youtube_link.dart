import 'package:android_intent_plus/android_intent.dart';
import 'package:flutter/foundation.dart';

/// YouTube links of the Android TV app: a song's search, opened in the
/// YouTube app on the TV or, through a QR code, on the phone.
abstract final class TvYoutubeLink {
  /// The YouTube apps that can open a search, the TV's own first. Android
  /// TV's default handler of `https` links is a stub browser that shows
  /// nothing, so the link goes to them by name.
  static const _apps = [
    'com.google.android.youtube.tv',
    'com.google.android.youtube',
  ];

  /// YouTube's search for a song, "title artist".
  static Uri search({required String title, required String artist}) {
    final query = [title, artist].where((s) => s.isNotEmpty).join(' ');
    return Uri.https('www.youtube.com', '/results', {'search_query': query});
  }

  /// Opens [search] in the first YouTube app installed. False when none
  /// is, or none took it.
  static Future<bool> openSearch({
    required String title,
    required String artist,
  }) async {
    final url = search(title: title, artist: artist).toString();
    for (final app in _apps) {
      final intent = AndroidIntent(
        action: 'action_view',
        data: url,
        package: app,
      );
      try {
        // `launch` would hand an intent no app named takes to any app.
        if (await intent.canResolveActivity() != true) continue;
        await intent.launch();
        return true;
      } catch (e) {
        debugPrint('YouTube search did not open in $app: $e');
      }
    }
    return false;
  }
}
