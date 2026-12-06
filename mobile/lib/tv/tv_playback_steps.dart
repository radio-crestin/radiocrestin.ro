import 'package:get_it/get_it.dart';

import '../appAudioHandler.dart';
import '../services/playlist_controller.dart';
import '../services/playlist_reconciler.dart';
import '../services/station_data_service.dart';

/// Previous, next and the 10-second jumps of the Android TV app, as Apple
/// TV steps (`PlaylistStep` in `NowPlayingView.swift`).
///
/// On a playlist, previous and next go through its items, then on to the
/// station before or after: a run through the stations with the remote
/// does not stop at a playlist. On a radio they change the station.
abstract final class TvPlaybackSteps {
  static AppAudioHandler get _audio => GetIt.instance<AppAudioHandler>();
  static PlaylistController get _playlist =>
      GetIt.instance<PlaylistController>();
  static StationDataService get _data => GetIt.instance<StationDataService>();

  /// How far a fast-forward or rewind jumps in a clip.
  static const jump = Duration(seconds: 10);

  static Future<void> next() => _step(1);

  static Future<void> previous() => _step(-1);

  static Future<void> _step(int direction) async {
    if (!_audio.isPlaylistMode || _hasItem(direction)) {
      return direction > 0 ? _audio.skipToNext() : _audio.skipToPrevious();
    }
    final String? slug = _audio.currentStation.valueOrNull?.slug;
    if (slug == null) return;
    final other = direction > 0
        ? _data.getNextStation(slug)
        : _data.getPreviousStation(slug);
    if (other != null) await _audio.playStation(other);
  }

  /// Whether the playlist has a playable item that way, without wrapping.
  static bool _hasItem(int direction) =>
      PlaylistNavigator.nextPlayableIndex(
        items: _playlist.items.value,
        fromIndex: _playlist.currentIndex.value,
        skipYoutube: _audio.isCarConnected || _audio.isCasting,
        loop: false,
        direction: direction,
      ) >=
      0;

  /// Whether the item playing has a timeline to jump in: a playlist's
  /// clip, not a radio or a live TV.
  static bool get canSeek =>
      _audio.isPlaylistMode && (_playlist.duration.value ?? Duration.zero) >
          Duration.zero;

  /// Jumps [by] in the clip, within its length.
  static Future<void> seekBy(Duration by) async {
    final length = _playlist.duration.value ?? Duration.zero;
    var to = _playlist.position.value + by;
    if (to < Duration.zero) to = Duration.zero;
    if (to > length) to = length;
    await _audio.seek(to);
  }

  /// Play or pause, as the remote's play/pause key.
  static Future<void> togglePlayPause() {
    final state = _audio.playbackState.value;
    return state.playing ? _audio.pause() : _audio.play();
  }
}
