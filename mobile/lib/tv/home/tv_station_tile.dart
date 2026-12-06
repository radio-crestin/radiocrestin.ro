import 'package:flutter/material.dart';

import '../../types/Station.dart';
import '../tv_theme.dart';
import '../widgets/tv_focusable.dart';
import '../widgets/tv_playing_bars.dart';
import 'tv_home_text.dart';

/// Which ways a favorite being moved can still go: its arrows.
typedef TvMoveSides = ({bool left, bool right});

/// A station's card on the Android TV home screen, as Apple TV draws it
/// (`StationCard.swift`): the logo square with a soft shadow, the name
/// and the song under it. In focus the logo is lifted and enlarged and its
/// shadow deepens, instead of a border. A heart marks a favorite, a
/// badge the station that plays (bars) or is paused.
class TvStationTile extends StatelessWidget {
  const TvStationTile({
    super.key,
    required this.station,
    required this.playback,
    required this.isFavorite,
    required this.focusNode,
    required this.onSelect,
    required this.onLongPress,
    required this.onArrow,
    required this.onFocused,
    this.isQuiet = false,
    this.moveSides,
  });

  final Station station;
  final TvPlayback playback;
  final bool isFavorite;
  final FocusNode focusNode;
  final VoidCallback onSelect;
  final VoidCallback onLongPress;
  final KeyEventResult Function(TraversalDirection direction) onArrow;
  final VoidCallback onFocused;

  /// Set while this favorite is being moved.
  final TvMoveSides? moveSides;

  /// While the player holds the focus the rows keep out of the eye, as
  /// Apple TV's at 30 %: a painted shade over the picture (never an
  /// opacity layer over the row) and a faded caption.
  final bool isQuiet;

  static const _quietChange = Duration(milliseconds: 350);

  static const _overhang = TvLook.tileSide * (TvLook.tileFocusScale - 1) / 2;

  @override
  Widget build(BuildContext context) {
    return TvFocusable(
      focusNode: focusNode,
      onSelect: onSelect,
      onLongPress: onLongPress,
      onArrow: onArrow,
      onFocusChange: (focused) {
        if (focused) onFocused();
      },
      semanticLabel: '${station.title}, ${TvHomeText.cardSubtitle(station)}',
      builder: (context, focused, _) => SizedBox(
        width: TvLook.tileSide,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            AnimatedScale(
              scale: focused ? TvLook.tileFocusScale : 1,
              duration: TvLook.focusChange,
              curve: Curves.easeOut,
              child: _Artwork(
                station: station,
                focused: focused,
                playback: playback,
                isFavorite: isFavorite,
                moveSides: moveSides,
                isQuiet: isQuiet,
              ),
            ),
            const SizedBox(height: TvLook.captionGap),
            AnimatedOpacity(
              opacity: isQuiet ? TvLook.quietRows : 1,
              duration: _quietChange,
              curve: Curves.easeInOut,
              child: _Caption(station: station, focused: focused),
            ),
          ],
        ),
      ),
    );
  }
}

class _Artwork extends StatelessWidget {
  const _Artwork({
    required this.station,
    required this.focused,
    required this.playback,
    required this.isFavorite,
    required this.moveSides,
    required this.isQuiet,
  });

  final Station station;
  final bool focused;
  final TvPlayback playback;
  final bool isFavorite;
  final TvMoveSides? moveSides;
  final bool isQuiet;

  @override
  Widget build(BuildContext context) {
    return AnimatedContainer(
      duration: TvLook.focusChange,
      curve: Curves.easeOut,
      width: TvLook.tileSide,
      height: TvLook.tileSide,
      decoration: BoxDecoration(
        color: TvColors.surfaceVariant,
        borderRadius: BorderRadius.circular(TvLook.tileRadius),
        boxShadow: [
          BoxShadow(
            color: Colors.black.withValues(alpha: focused ? 0.7 : 0.5),
            blurRadius: focused ? 16 : 6,
            offset: Offset(0, focused ? 12 : 4),
          ),
        ],
      ),
      clipBehavior: Clip.antiAlias,
      child: Stack(
        fit: StackFit.expand,
        children: [
          station.displayThumbnail(cacheWidth: 256),
          Positioned(top: 5, left: 5, child: _KindBadge(station: station)),
          Positioned(
            top: 5,
            right: 5,
            child: Row(
              children: [
                if (playback != TvPlayback.notCurrent)
                  _PlayingBadge(
                    isTv: station.isTv,
                    isPaused: playback == TvPlayback.paused,
                  ),
                if (isFavorite && playback != TvPlayback.notCurrent)
                  const SizedBox(width: 3),
                if (isFavorite) const _HeartBadge(),
              ],
            ),
          ),
          if (moveSides case final sides?) _MoveArrows(sides: sides),
          TweenAnimationBuilder<double>(
            tween: Tween(end: isQuiet ? 1 - TvLook.quietRows : 0),
            duration: TvStationTile._quietChange,
            curve: Curves.easeInOut,
            builder: (context, a, _) => a == 0
                ? const SizedBox.shrink()
                : ColoredBox(color: Colors.black.withValues(alpha: a)),
          ),
        ],
      ),
    );
  }
}

const double _badgeSide = 18;
const Color _pausedFill = Color(0x8C000000);

class _HeartBadge extends StatelessWidget {
  const _HeartBadge();

  @override
  Widget build(BuildContext context) {
    return Container(
      width: _badgeSide,
      height: _badgeSide,
      decoration:
          const BoxDecoration(color: _pausedFill, shape: BoxShape.circle),
      child:
          const Icon(Icons.favorite_rounded, size: 10, color: TvColors.primary),
    );
  }
}

class _PlayingBadge extends StatelessWidget {
  const _PlayingBadge({required this.isTv, required this.isPaused});

  final bool isTv;
  final bool isPaused;

  @override
  Widget build(BuildContext context) {
    final sign = isPaused
        ? const Icon(Icons.pause_rounded, size: 11, color: Colors.white)
        : const TvPlayingBars(isPlaying: true, height: 9);
    return AnimatedContainer(
      duration: TvLook.focusChange,
      height: _badgeSide,
      width: isTv ? null : _badgeSide,
      padding: EdgeInsets.symmetric(horizontal: isTv ? 6 : 0),
      decoration: BoxDecoration(
        color: isPaused ? _pausedFill : TvColors.primary,
        borderRadius: BorderRadius.circular(_badgeSide / 2),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          sign,
          if (isTv) ...[
            const SizedBox(width: 3),
            const Text('LIVE',
                style: TextStyle(
                    color: Colors.white,
                    fontSize: 8,
                    fontWeight: FontWeight.w900)),
          ],
        ],
      ),
    );
  }
}

class _KindBadge extends StatelessWidget {
  const _KindBadge({required this.station});

  final Station station;

  @override
  Widget build(BuildContext context) {
    if (station.isTv) {
      return Container(
        padding: const EdgeInsets.symmetric(horizontal: 5, vertical: 2),
        decoration: BoxDecoration(
          color: TvColors.primary,
          borderRadius: BorderRadius.circular(9),
        ),
        child: const Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(Icons.tv_rounded, size: 8, color: Colors.white),
            SizedBox(width: 2),
            Text('TV',
                style: TextStyle(
                    color: Colors.white,
                    fontSize: 8,
                    fontWeight: FontWeight.w900)),
          ],
        ),
      );
    }
    if (station.isPlaylist) {
      return Container(
        padding: const EdgeInsets.all(3),
        decoration: const BoxDecoration(
            color: Color(0x99000000), shape: BoxShape.circle),
        child: const Icon(Icons.video_library_rounded,
            size: 9, color: Colors.white),
      );
    }
    return const SizedBox.shrink();
  }
}

class _MoveArrows extends StatelessWidget {
  const _MoveArrows({required this.sides});

  final TvMoveSides sides;

  @override
  Widget build(BuildContext context) {
    Widget arrow(IconData icon, bool shows) => AnimatedOpacity(
          opacity: shows ? 1 : 0,
          duration: TvLook.focusChange,
          child: Container(
            width: _badgeSide,
            height: _badgeSide,
            decoration:
                const BoxDecoration(color: _pausedFill, shape: BoxShape.circle),
            child: Icon(icon, size: 14, color: Colors.white),
          ),
        );
    return Padding(
      padding: const EdgeInsets.all(4),
      child: Row(
        children: [
          arrow(Icons.chevron_left_rounded, sides.left),
          const Spacer(),
          arrow(Icons.chevron_right_rounded, sides.right),
        ],
      ),
    );
  }
}

/// The name and the song under the logo. In focus they move down and out
/// with the lifted logo and the name shows whole, smaller when long.
class _Caption extends StatelessWidget {
  const _Caption({required this.station, required this.focused});

  final Station station;
  final bool focused;

  @override
  Widget build(BuildContext context) {
    final subtitle = TvHomeText.cardSubtitle(station);
    return SizedBox(
      height: TvLook.captionHeight,
      child: OverflowBox(
        alignment: Alignment.topLeft,
        maxWidth: TvLook.tileSide * TvLook.tileFocusScale,
        child: TweenAnimationBuilder<double>(
          tween: Tween(end: focused ? TvStationTile._overhang : 0),
          duration: TvLook.focusChange,
          curve: Curves.easeOut,
          builder: (context, shift, child) => Transform.translate(
            offset: Offset(-shift, shift),
            child: child,
          ),
          child: SizedBox(
            width: focused
                ? TvLook.tileSide * TvLook.tileFocusScale
                : TvLook.tileSide,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                _name(),
                const SizedBox(height: 2),
                AnimatedSwitcher(
                  duration: TvLook.contentChange,
                  child: Text(
                    subtitle.isEmpty ? ' ' : subtitle,
                    key: ValueKey(subtitle),
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(
                      fontSize: 11,
                      color: focused
                          ? TvColors.textSecondary
                          : TvColors.textTertiary,
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  Widget _name() {
    final text = Text(
      station.title,
      maxLines: 1,
      overflow: focused ? TextOverflow.visible : TextOverflow.ellipsis,
      softWrap: false,
      style: TextStyle(
        fontSize: 12.5,
        fontWeight: FontWeight.w600,
        color: focused ? Colors.white : TvLook.cardTitle,
      ),
    );
    if (!focused) return text;
    return FittedBox(
      fit: BoxFit.scaleDown,
      alignment: Alignment.centerLeft,
      child: text,
    );
  }
}
