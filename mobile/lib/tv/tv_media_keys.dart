import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';
import 'package:get_it/get_it.dart';

import '../appAudioHandler.dart';
import 'tv_playback_steps.dart';

/// The remote's media keys, on every Android TV screen.
///
/// Play/pause, play and pause; next and previous (through a playlist's
/// items, then the stations, see [TvPlaybackSteps]); fast-forward and
/// rewind jump 10 s in a clip and change the station on a radio; the
/// channel keys change the station. It sits under the D-pad navigator,
/// whose own shortcuts would otherwise take next and previous to move
/// the focus.
class TvMediaKeys extends StatelessWidget {
  const TvMediaKeys({super.key, required this.child});

  final Widget child;

  @override
  Widget build(BuildContext context) {
    return Focus(
      canRequestFocus: false,
      skipTraversal: true,
      onKeyEvent: (_, event) => handle(event),
      child: child,
    );
  }

  /// Acts on a media key; ignores every other key.
  static KeyEventResult handle(KeyEvent event) {
    final action = _actions[event.logicalKey];
    if (action == null) return KeyEventResult.ignored;
    if (event is KeyDownEvent) action();
    return KeyEventResult.handled;
  }

  static AppAudioHandler get _audio => GetIt.instance<AppAudioHandler>();

  static final Map<LogicalKeyboardKey, VoidCallback> _actions = {
    LogicalKeyboardKey.mediaPlayPause: TvPlaybackSteps.togglePlayPause,
    LogicalKeyboardKey.mediaPlay: () => _audio.play(),
    LogicalKeyboardKey.mediaPause: () => _audio.pause(),
    LogicalKeyboardKey.mediaStop: () => _audio.pause(),
    LogicalKeyboardKey.mediaTrackNext: TvPlaybackSteps.next,
    LogicalKeyboardKey.mediaTrackPrevious: TvPlaybackSteps.previous,
    LogicalKeyboardKey.channelUp: TvPlaybackSteps.next,
    LogicalKeyboardKey.channelDown: TvPlaybackSteps.previous,
    LogicalKeyboardKey.mediaFastForward: () => TvPlaybackSteps.canSeek
        ? TvPlaybackSteps.seekBy(TvPlaybackSteps.jump)
        : TvPlaybackSteps.next(),
    LogicalKeyboardKey.mediaRewind: () => TvPlaybackSteps.canSeek
        ? TvPlaybackSteps.seekBy(-TvPlaybackSteps.jump)
        : TvPlaybackSteps.previous(),
  };
}
