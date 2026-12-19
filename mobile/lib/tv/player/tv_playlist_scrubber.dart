import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:get_it/get_it.dart';

import '../../services/playlist_controller.dart';
import '../tv_playback_steps.dart';
import '../tv_seek_scrub.dart';
import '../tv_theme.dart';

/// A playlist item's progress over the player's buttons, which Up from
/// the buttons focuses, as Apple TV's `VodScrubber`.
///
/// At rest a thin track with the time played and the length. In focus a
/// white dot in a soft light marks the position and the times turn white;
/// Left and Right move through the clip, 10 s a press and faster while
/// held ([TvSeekScrub]), OK plays or pauses. The track keeps its place
/// whether in focus or not, so nothing around it moves.
class TvPlaylistScrubber extends StatelessWidget {
  const TvPlaylistScrubber({
    super.key,
    required this.focusNode,
    required this.onArrow,
    required this.onPress,
  });

  final FocusNode focusNode;

  /// Up and Down, which leave the bar.
  final KeyEventResult Function(TraversalDirection to) onArrow;
  final VoidCallback onPress;

  /// From the bar's top to the middle of its track.
  static const trackCenter = _dotBox / 2;
  static const _dotBox = 16.0;

  static final _horizontal = {
    LogicalKeyboardKey.arrowLeft: -1,
    LogicalKeyboardKey.arrowRight: 1,
  };
  static final _vertical = {
    LogicalKeyboardKey.arrowUp: TraversalDirection.up,
    LogicalKeyboardKey.arrowDown: TraversalDirection.down,
  };

  PlaylistController get _playlist => GetIt.instance<PlaylistController>();

  KeyEventResult _onKey(FocusNode node, KeyEvent event) {
    final scrub = TvSeekScrub.instance;
    final direction = _horizontal[event.logicalKey];
    if (direction != null) {
      if (event is KeyUpEvent) {
        scrub.release();
      } else {
        scrub.step(direction, isRepeat: event is KeyRepeatEvent);
      }
      return KeyEventResult.handled;
    }
    final to = _vertical[event.logicalKey];
    if (to != null) {
      return event is KeyUpEvent ? KeyEventResult.handled : onArrow(to);
    }
    final isSelect = event.logicalKey == LogicalKeyboardKey.select ||
        event.logicalKey == LogicalKeyboardKey.enter;
    if (isSelect) {
      if (event is KeyDownEvent) onPress();
      return KeyEventResult.handled;
    }
    return KeyEventResult.ignored;
  }

  @override
  Widget build(BuildContext context) {
    final scrub = TvSeekScrub.instance;
    return StreamBuilder<Duration?>(
      stream: _playlist.duration.stream,
      initialData: _playlist.duration.value,
      builder: (context, lengthSnapshot) {
        final length = lengthSnapshot.data ?? Duration.zero;
        // Nothing to move through until the clip says how long it is.
        return ExcludeFocus(
          excluding: length <= Duration.zero,
          child: Focus(
            focusNode: focusNode,
            onKeyEvent: _onKey,
            child: ListenableBuilder(
              listenable: Listenable.merge([focusNode, scrub]),
              builder: (context, _) => StreamBuilder<Duration>(
                stream: _playlist.position.stream,
                initialData: _playlist.position.value,
                builder: (context, snapshot) => _Bar(
                  at: scrub.target ?? snapshot.data ?? Duration.zero,
                  length: length,
                  isFocused: focusNode.hasFocus,
                  onStep: (direction) {
                    scrub.step(direction, isRepeat: false);
                    scrub.release();
                  },
                ),
              ),
            ),
          ),
        );
      },
    );
  }
}

class _Bar extends StatelessWidget {
  const _Bar({
    required this.at,
    required this.length,
    required this.isFocused,
    required this.onStep,
  });

  final Duration at;
  final Duration length;
  final bool isFocused;

  /// TalkBack's increase and decrease.
  final ValueChanged<int> onStep;

  static const _track = 4.0;
  static const _dot = 14.0;
  static const _glow = 34.0;

  static String _time(Duration d) {
    final hours = d.inHours;
    final minutes = d.inMinutes % 60;
    final seconds = (d.inSeconds % 60).toString().padLeft(2, '0');
    if (hours > 0) {
      return '$hours:${minutes.toString().padLeft(2, '0')}:$seconds';
    }
    return '$minutes:$seconds';
  }

  @override
  Widget build(BuildContext context) {
    final known = length > Duration.zero;
    final share = known
        ? (at.inMilliseconds / length.inMilliseconds).clamp(0.0, 1.0)
        : 0.0;
    final style = TextStyle(
      color: isFocused ? Colors.white : TvColors.textSecondary,
      fontSize: 10,
      fontFeatures: const [FontFeature.tabularFigures()],
    );
    String spoken(Duration d) =>
        '${_time(d)} din ${known ? _time(length) : '–:––'}';
    Duration moved(int direction) {
      final to = at + TvPlaybackSteps.jump * direction;
      if (to < Duration.zero) return Duration.zero;
      return known && to > length ? length : to;
    }

    return Semantics(
      slider: true,
      label: 'Poziția în clip',
      value: spoken(at),
      increasedValue: spoken(moved(1)),
      decreasedValue: spoken(moved(-1)),
      onIncrease: () => onStep(1),
      onDecrease: () => onStep(-1),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          SizedBox(
            height: TvPlaylistScrubber._dotBox,
            child: LayoutBuilder(
              builder: (context, box) {
                final x = box.maxWidth * share;
                return Stack(
                  clipBehavior: Clip.none,
                  alignment: Alignment.centerLeft,
                  children: [
                    _capsule(box.maxWidth, const Color(0x33FFFFFF)),
                    _capsule(x.clamp(_track, box.maxWidth), TvColors.primary),
                    Positioned(
                      left: x - _glow / 2,
                      top: TvPlaylistScrubber.trackCenter - _glow / 2,
                      child: _Dot(isShown: isFocused),
                    ),
                  ],
                );
              },
            ),
          ),
          const SizedBox(height: 1),
          AnimatedDefaultTextStyle(
            duration: TvLook.focusChange,
            style: style,
            child: Row(
              children: [
                Text(_time(at)),
                const Spacer(),
                Text(known ? _time(length) : '–:––'),
              ],
            ),
          ),
        ],
      ),
    );
  }

  static Widget _capsule(double width, Color color) => Container(
        width: width,
        height: _track,
        decoration: BoxDecoration(
          color: color,
          borderRadius: BorderRadius.circular(_track / 2),
        ),
      );
}

/// The position in focus: a white dot in a soft light, which says the bar
/// holds the focus as the buttons' white fill does. It grows in, a small
/// area scaled, never faded through a layer.
class _Dot extends StatelessWidget {
  const _Dot({required this.isShown});

  final bool isShown;

  @override
  Widget build(BuildContext context) {
    return AnimatedScale(
      scale: isShown ? 1 : 0,
      duration: TvLook.focusChange,
      curve: isShown ? Curves.easeOutBack : Curves.easeIn,
      child: Container(
        width: _Bar._glow,
        height: _Bar._glow,
        alignment: Alignment.center,
        decoration: const BoxDecoration(
          shape: BoxShape.circle,
          gradient: RadialGradient(
            colors: [Color(0x59FFFFFF), Color(0x00FFFFFF)],
          ),
        ),
        child: Container(
          width: _Bar._dot,
          height: _Bar._dot,
          decoration: const BoxDecoration(
            color: Colors.white,
            shape: BoxShape.circle,
            boxShadow: [
              BoxShadow(
                  color: Color(0x66000000),
                  blurRadius: 6,
                  offset: Offset(0, 2)),
            ],
          ),
        ),
      ),
    );
  }
}
