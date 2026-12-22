import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/scheduler.dart';
import 'package:get_it/get_it.dart';

import '../appAudioHandler.dart';
import '../services/analytics_service.dart';
import '../services/playlist_controller.dart';
import '../services/playlist_reconciler.dart';
import '../services/station_data_service.dart';
import '../types/Station.dart';

/// Previous, next and the 10-second jumps of the Android TV app, as Apple
/// TV steps (`PlaylistStep` in `NowPlayingView.swift`).
///
/// On a playlist, previous and next go through its items, then on to the
/// station before or after: a run through the stations with the remote
/// does not stop at a playlist. On a radio they change the station.
///
/// A station picked shows at once ([tuning]): the player gets it after
/// the frame, so nothing on screen waits for it (the user: "when changing
/// between stations from the button I want instant response and fast
/// playback").
abstract final class TvPlaybackSteps {
  static AppAudioHandler get _audio => GetIt.instance<AppAudioHandler>();
  static PlaylistController get _playlist =>
      GetIt.instance<PlaylistController>();
  static StationDataService get _data => GetIt.instance<StationDataService>();

  /// How far a fast-forward or rewind jumps in a clip.
  static const jump = Duration(seconds: 10);

  static Future<void> next() => _step(1);

  static Future<void> previous() => _step(-1);

  /// The station last picked on the TV until the player has it (its
  /// `currentStation`; see [TvPlayerModel]): the screen shows it from the
  /// press's own frame on, while the player stops the last one and
  /// connects, and a press after it steps on from it, so quick presses
  /// walk the stations one by one.
  static final tuning = ValueNotifier<Station?>(null);

  /// Long enough for any station change; then the screen goes back to what
  /// the player has, should the change have come to nothing.
  static const _patience = Duration(seconds: 8);
  static Timer? _giveUp;

  /// Plays [station], shown at once ([tuning]); the player gets it right
  /// after this frame. The context, as `AppAudioHandler.playStation`'s.
  ///
  /// Not at once, though `playStation` shows the station before it awaits
  /// anything: measured in a profile build on the Android TV emulator, a
  /// call in the press drew the press's frame in about 100 ms, not 47 (the
  /// switch's work and what it sets off ran before it), and the stream's
  /// load started no sooner (90 ms after the press, not 78): the UI
  /// isolate shares Android's main thread, where the old player's pause
  /// is answered only after the frame anyway. A debug build's slow frames
  /// (85-180 ms) make the wait look far longer than it is.
  static void tuneIn(Station station,
      {bool? fromFavorites, String? fromGroup}) {
    tuning.value = station;
    _giveUp?.cancel();
    _giveUp = Timer(_patience, tuned);
    SchedulerBinding.instance
      ..addPostFrameCallback((_) {
        // A later press took over within the frame: it plays instead.
        if (tuning.value?.id != station.id) return;
        _audio.playStation(station,
            fromFavorites: fromFavorites, fromGroup: fromGroup);
      })
      ..ensureVisualUpdate();
  }

  /// The player has the station picked, or gave up on it.
  static void tuned() {
    _giveUp?.cancel();
    tuning.value = null;
  }

  /// The station picked, while the player still has another.
  static Station? get picked {
    final station = tuning.value;
    final current = _audio.currentStation.valueOrNull;
    return station != null && station.id != current?.id ? station : null;
  }

  static Future<void> _step(int direction) async {
    final picked = TvPlaybackSteps.picked;
    final from = picked ?? _audio.currentStation.valueOrNull;
    // A playlist's own items, unless another station is on its way.
    if (picked == null && _audio.isPlaylistMode && _hasItem(direction)) {
      return direction > 0 ? _audio.skipToNext() : _audio.skipToPrevious();
    }
    if (from == null) {
      return direction > 0 ? _audio.skipToNext() : _audio.skipToPrevious();
    }
    final String slug = from.slug;
    final other = direction > 0
        ? _data.getNextStation(slug)
        : _data.getPreviousStation(slug);
    if (other == null) return;
    if (other.slug != slug) {
      AnalyticsService.instance.trackStationSkip(
          slug, other.slug, direction > 0 ? 'next' : 'previous');
    }
    tuneIn(other);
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
      _audio.isPlaylistMode &&
      (_playlist.duration.value ?? Duration.zero) > Duration.zero;

  /// Play or pause, as the remote's play/pause key.
  static Future<void> togglePlayPause() {
    final state = _audio.playbackState.value;
    return state.playing ? _audio.pause() : _audio.play();
  }
}
