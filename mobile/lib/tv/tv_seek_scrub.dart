import 'package:flutter/foundation.dart';
import 'package:get_it/get_it.dart';

import '../appAudioHandler.dart';
import '../services/playlist_controller.dart';
import 'tv_playback_steps.dart';

/// Moves through a playlist's clip with the remote, as Apple TV's
/// `VodScrubber`: a press jumps 10 s; a held key runs faster the longer
/// it is held. The bar shows where it will land ([target]) and the clip
/// seeks there once the key is let go, not at every repeat.
///
/// Driven by Left and Right on the focused progress bar and by the
/// remote's fast-forward and rewind keys.
class TvSeekScrub extends ChangeNotifier {
  TvSeekScrub._();

  static final instance = TvSeekScrub._();

  PlaylistController get _playlist => GetIt.instance<PlaylistController>();

  /// Where the clip will seek to; null when no key is moving it.
  Duration? target;

  DateTime? _heldSince;
  DateTime? _lastStep;
  int _seekTurn = 0;

  /// Clip seconds a held key moves per second held: faster the longer it
  /// is held, as a video player's scrubbing.
  static double _speed(Duration held) {
    if (held < const Duration(milliseconds: 1500)) return 20;
    if (held < const Duration(seconds: 4)) return 60;
    return 180;
  }

  /// A press toward the end ([direction] 1) or the start (-1); [isRepeat]
  /// while the key is held.
  void step(int direction, {required bool isRepeat}) {
    if (!TvPlaybackSteps.canSeek) return;
    final now = DateTime.now();
    final from = target ?? _playlist.position.value;
    Duration by;
    if (!isRepeat || _heldSince == null) {
      _heldSince = now;
      by = TvPlaybackSteps.jump;
    } else {
      final elapsed = now.difference(_lastStep ?? now);
      final seconds =
          _speed(now.difference(_heldSince!)) * elapsed.inMilliseconds / 1000;
      by = Duration(milliseconds: (seconds * 1000).round());
    }
    _lastStep = now;
    target = _clamp(from + by * direction);
    notifyListeners();
  }

  /// The key was let go: the clip seeks to [target].
  Future<void> release() async {
    final to = target;
    _heldSince = null;
    _lastStep = null;
    if (to == null) return;
    final turn = ++_seekTurn;
    try {
      await GetIt.instance<AppAudioHandler>().seek(to);
    } finally {
      // The bar keeps the target until the clip has moved there.
      if (turn == _seekTurn) {
        target = null;
        notifyListeners();
      }
    }
  }

  Duration _clamp(Duration at) {
    final length = _playlist.duration.value ?? Duration.zero;
    if (at < Duration.zero) return Duration.zero;
    return at > length ? length : at;
  }
}
