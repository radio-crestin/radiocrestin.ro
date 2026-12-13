import 'dart:async';

import 'package:flutter/foundation.dart';

import '../../services/song_history_service.dart';

/// A song the station played before the one on now.
@immutable
class TvRecentSong {
  const TvRecentSong({
    required this.title,
    required this.artist,
    required this.startedAt,
    this.thumbnailUrl,
    this.youtubeUrl,
  });

  final String title;
  final String artist;
  final DateTime startedAt;
  final String? thumbnailUrl;

  /// The song's own YouTube video; null for most songs.
  final String? youtubeUrl;
}

/// A station's songs before the one heard, newest first, for "Melodii
/// recente": the last hour first, then an hour further back each time the
/// list asks for more ([loadOlder]), as far as the listener goes down.
///
/// The paging, the same on Apple TV:
/// - The first page is the API's default window, the hour before now.
/// - Each next page is the hour before the oldest one fetched, both bounds
///   sent (`from_timestamp`, `to_timestamp`): one hour, well under the
///   API's 24 h, and past windows never change, so the CDN keeps them.
/// - It stops after [emptyPagesToStop] hours in a row with no song, or
///   once [depth] back from the moment heard.
/// - A failed page is tried again on the next ask, after [retryAfter].
///
/// A new song on the same station fetches the first page again and keeps
/// the older ones; another station starts over.
class TvRecentSongs extends ChangeNotifier {
  TvRecentSongs({required this.heardNow});

  /// The instant the listener hears now: songs after it aren't shown.
  final DateTime Function() heardNow;

  static const pageLength = Duration(hours: 1);
  static const emptyPagesToStop = 3;
  static const depth = Duration(hours: 24);
  static const retryAfter = Duration(seconds: 10);

  /// Null while the first page loads, or for a playlist.
  List<TvRecentSong>? songs;

  /// An older page is on its way: the list shows a spinner at its end.
  bool isLoadingOlder = false;

  String? _slug;
  int? _shownSongId;
  final _items = <String, SongHistoryItem>{};

  /// The start of the oldest page fetched, in Unix seconds.
  int? _coveredFrom;
  int _emptyInARow = 0;
  DateTime? _failedAt;

  /// Bumped for another station: pages of the one before are dropped.
  int _generation = 0;

  /// Whether going down can bring older songs.
  bool get hasOlder {
    final from = _coveredFrom;
    if (from == null || _emptyInARow >= emptyPagesToStop) return false;
    final reached = DateTime.fromMillisecondsSinceEpoch(from * 1000);
    return heardNow().difference(reached) < depth;
  }

  /// The station [slug] plays the song [songId]: its last hour, again for a
  /// new song. A null [slug] (nothing on, or a playlist) has no songs.
  void show(String? slug, int songId) {
    if (slug == _slug && songId == _shownSongId) return;
    if (slug != _slug) _startOver(slug);
    _shownSongId = songId;
    if (slug == null) {
      notifyListeners();
      return;
    }
    final generation = _generation;
    SongHistoryService.fetchHistory(slug).then((page) {
      if (generation != _generation) return;
      if (page != null) {
        _add(page.history);
        final from = _coveredFrom;
        if (from == null || page.fromTimestamp < from) {
          _coveredFrom = page.fromTimestamp;
        }
      }
      _publish();
    });
  }

  void _startOver(String? slug) {
    _generation++;
    _slug = slug;
    _items.clear();
    _coveredFrom = null;
    _emptyInARow = 0;
    _failedAt = null;
    isLoadingOlder = false;
    songs = null;
  }

  /// Fetches the hour before the oldest one fetched and adds its songs.
  /// Does nothing while one loads, once there is nothing further back, or
  /// shortly after a failure.
  Future<void> loadOlder() async {
    final slug = _slug;
    final to = _coveredFrom;
    final failedAt = _failedAt;
    if (slug == null || to == null || isLoadingOlder || !hasOlder) return;
    if (failedAt != null &&
        DateTime.now().difference(failedAt) < retryAfter) {
      return;
    }
    isLoadingOlder = true;
    notifyListeners();
    final from = to - pageLength.inSeconds;
    final generation = _generation;
    final page = await SongHistoryService.fetchHistory(slug,
        fromTimestamp: from, toTimestamp: to);
    if (generation != _generation) return;
    isLoadingOlder = false;
    if (page == null) {
      _failedAt = DateTime.now();
      notifyListeners();
      return;
    }
    _failedAt = null;
    final added = _add(page.history);
    _emptyInARow = added == 0 ? _emptyInARow + 1 : 0;
    _coveredFrom = from;
    _publish();
  }

  @override
  void dispose() {
    // A page still on its way finds another generation and is dropped.
    _generation++;
    super.dispose();
  }

  /// Adds [items], once each; returns how many songs were new.
  int _add(List<SongHistoryItem> items) {
    var added = 0;
    for (final item in items) {
      if (!item.hasSong || _items.containsKey(item.timestamp)) continue;
      _items[item.timestamp] = item;
      added++;
    }
    return added;
  }

  /// The songs before the one shown, as Apple TV's `SongTimeline.before`:
  /// never the shown one, nor one after it, nor one not heard yet.
  void _publish() {
    var heard = SongHistoryService.playedBefore(_items.values, heardNow());
    final shown = heard.indexWhere((item) => item.songId == _shownSongId);
    if (shown >= 0) heard = heard.sublist(shown + 1);
    songs = [
      for (final item in heard)
        TvRecentSong(
          title: item.displaySongName ?? '',
          artist: item.displayArtistName ?? '',
          startedAt: item.dateTime,
          thumbnailUrl: item.songThumbnailUrl,
          youtubeUrl: item.songYoutubeUrl,
        ),
    ];
    notifyListeners();
  }
}
