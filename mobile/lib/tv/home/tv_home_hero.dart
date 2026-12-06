import 'package:flutter/material.dart';

import '../../types/Station.dart';
import '../tv_theme.dart';
import '../widgets/tv_blurred_artwork.dart';
import '../widgets/tv_circle_button.dart';
import '../widgets/tv_playing_bars.dart';
import 'tv_home_focus.dart';
import 'tv_home_text.dart';

/// Why the hero shows its station (Apple TV's `HomeHeroStation`).
enum TvHeroReason { current, heardLast, first }

/// What the hero's buttons and corner ask for.
class TvHeroActions {
  const TvHeroActions({
    required this.onPrevious,
    required this.onPlayPause,
    required this.onNext,
    required this.onOpenPlayer,
    required this.onOpenSettings,
    required this.onArrow,
  });

  final VoidCallback onPrevious;
  final VoidCallback onPlayPause;
  final VoidCallback onNext;
  final VoidCallback onOpenPlayer;
  final VoidCallback onOpenSettings;

  /// Steers the focus from a control of the hero ([TvHeroControl]).
  final KeyEventResult Function(TvHeroControl from, TraversalDirection to)
      onArrow;
}

/// The hero's focusable controls.
enum TvHeroControl { previous, play, next, player, settings }

/// The top of the home screen: the station that plays, large, with its
/// buttons, and the brand and the corner buttons over it.
///
/// As Apple TV's `HomeHero` and `HomeChrome`: the artwork, then a pink
/// status line ("SE AUDE ACUM · POST FAVORIT"), the name, the listeners
/// and categories, the song with bars that move while it plays, and round
/// previous / play / next buttons without names. The full player and
/// Settings wait in the top right corner, reached by Up (or Right from
/// the last button).
class TvHomeHero extends StatelessWidget {
  const TvHomeHero({
    super.key,
    required this.station,
    required this.reason,
    required this.playback,
    required this.isConnecting,
    required this.isFavorite,
    required this.categories,
    required this.focus,
    required this.actions,
  });

  final Station? station;
  final TvHeroReason reason;
  final TvPlayback playback;
  final bool isConnecting;
  final bool isFavorite;
  final List<String> categories;
  final TvHomeFocus focus;
  final TvHeroActions actions;

  @override
  Widget build(BuildContext context) {
    final station = this.station;
    return SizedBox(
      height: TvLook.heroHeight,
      child: Stack(
        clipBehavior: Clip.none,
        children: [
          if (station != null)
            Positioned(
              top: 0,
              left: 0,
              right: 0,
              height: TvLook.heroHeight + 120,
              child: _Backdrop(station: station),
            ),
          const Positioned(
            top: TvLook.topBarTop + 6,
            left: TvLook.margin,
            child: _BrandMark(),
          ),
          Positioned(
            top: TvLook.topBarTop,
            right: TvLook.margin,
            child: _Corner(
              focus: focus,
              actions: actions,
              hasStation: station != null,
            ),
          ),
          if (station != null)
            Positioned(
              top: TvLook.heroContentTop,
              left: TvLook.margin,
              right: TvLook.margin,
              height: TvLook.heroArtworkSide,
              child: _Details(hero: this, station: station),
            ),
        ],
      ),
    );
  }
}

/// The station's colours behind the hero, fading into the page's charcoal
/// under the first row.
class _Backdrop extends StatelessWidget {
  const _Backdrop({required this.station});

  final Station station;

  @override
  Widget build(BuildContext context) {
    // A gradient painted over the wash rather than a mask: a mask is a
    // layer the size of the hero, redrawn with it.
    return RepaintBoundary(
      child: Stack(
        fit: StackFit.expand,
        children: [
          AnimatedSwitcher(
            duration: TvLook.contentChange,
            child: TvBlurredArtwork(
              key: ValueKey(station.id),
              station: station,
              dim: 0.35,
            ),
          ),
          const DecoratedBox(
            decoration: BoxDecoration(
              gradient: LinearGradient(
                begin: Alignment.topCenter,
                end: Alignment.bottomCenter,
                stops: [0, 0.45, 1],
                colors: [
                  Color(0x4D24262B),
                  Color(0x9921232A),
                  TvLook.backdropMiddle,
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _BrandMark extends StatelessWidget {
  const _BrandMark();

  @override
  Widget build(BuildContext context) {
    return Row(
      children: [
        Container(
          width: 24,
          height: 24,
          decoration: BoxDecoration(
            color: TvColors.primary,
            borderRadius: BorderRadius.circular(6),
          ),
          child: const Icon(Icons.radio_rounded, color: Colors.white, size: 15),
        ),
        const SizedBox(width: 8),
        const Text(
          'Radio Crestin',
          style: TextStyle(
            color: Colors.white,
            fontSize: 14,
            fontWeight: FontWeight.w600,
          ),
        ),
      ],
    );
  }
}

class _Corner extends StatelessWidget {
  const _Corner({
    required this.focus,
    required this.actions,
    required this.hasStation,
  });

  final TvHomeFocus focus;
  final TvHeroActions actions;
  final bool hasStation;

  @override
  Widget build(BuildContext context) {
    return Row(
      children: [
        if (hasStation) ...[
          TvCircleButton(
            icon: Icons.open_in_full_rounded,
            label: 'Deschide playerul',
            size: TvLook.cornerButtonSide,
            focusNode: focus.player,
            onPressed: actions.onOpenPlayer,
            onArrow: (to) => actions.onArrow(TvHeroControl.player, to),
          ),
          const SizedBox(width: TvLook.buttonGap),
        ],
        TvCircleButton(
          icon: Icons.settings_rounded,
          label: 'Setări',
          size: TvLook.cornerButtonSide,
          focusNode: focus.settings,
          onPressed: actions.onOpenSettings,
          onArrow: (to) => actions.onArrow(TvHeroControl.settings, to),
        ),
      ],
    );
  }
}

class _Details extends StatelessWidget {
  const _Details({required this.hero, required this.station});

  final TvHomeHero hero;
  final Station station;

  @override
  Widget build(BuildContext context) {
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        _Artwork(station: station),
        const SizedBox(width: TvLook.heroGap),
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              AnimatedSwitcher(
                duration: TvLook.contentChange,
                layoutBuilder: _topLeft,
                child: _Lines(key: ValueKey(station.id), hero: hero),
              ),
              const Spacer(),
              _Buttons(hero: hero),
            ],
          ),
        ),
      ],
    );
  }

  static Widget _topLeft(Widget? current, List<Widget> previous) => Stack(
        alignment: Alignment.topLeft,
        children: [...previous, if (current != null) current],
      );
}

class _Artwork extends StatelessWidget {
  const _Artwork({required this.station});

  final Station station;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: TvLook.heroArtworkSide,
      height: TvLook.heroArtworkSide,
      decoration: BoxDecoration(
        color: TvColors.surfaceVariant,
        borderRadius: BorderRadius.circular(11),
        boxShadow: const [
          BoxShadow(
              color: Color(0x8C000000), blurRadius: 30, offset: Offset(0, 16)),
        ],
      ),
      clipBehavior: Clip.antiAlias,
      child: AnimatedSwitcher(
        duration: TvLook.contentChange,
        child: KeyedSubtree(
          key: ValueKey(station.id),
          child: station.displayThumbnail(cacheWidth: 400, sourceWidth: 400),
        ),
      ),
    );
  }
}

class _Lines extends StatelessWidget {
  const _Lines({super.key, required this.hero});

  final TvHomeHero hero;

  @override
  Widget build(BuildContext context) {
    final station = hero.station!;
    final status = TvHomeText.status(
      station,
      playback: hero.playback,
      isConnecting: hero.isConnecting,
      wasHeardLast: hero.reason == TvHeroReason.heardLast,
      isFavorite: hero.isFavorite,
    );
    final details = TvHomeText.details(station, hero.categories);
    final song = TvHomeText.onAir(station);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        AnimatedSwitcher(
          duration: TvLook.contentChange,
          child: Text(
            status,
            key: ValueKey(status),
            style: const TextStyle(
              color: TvLook.primaryBright,
              fontSize: 11.5,
              fontWeight: FontWeight.w700,
              letterSpacing: 1.2,
            ),
          ),
        ),
        const SizedBox(height: 4),
        SizedBox(
          height: 46,
          child: FittedBox(
            fit: BoxFit.scaleDown,
            alignment: Alignment.centerLeft,
            child: Text(
              station.title,
              maxLines: 1,
              style: const TextStyle(
                color: Colors.white,
                fontSize: 38,
                fontWeight: FontWeight.w800,
                height: 1.15,
              ),
            ),
          ),
        ),
        const SizedBox(height: 5),
        Text(
          details.isEmpty ? ' ' : details,
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          style: const TextStyle(color: TvColors.textSecondary, fontSize: 12.5),
        ),
        const SizedBox(height: 8),
        _SongLine(song: song, playing: _barsMove),
      ],
    );
  }

  bool get _barsMove =>
      hero.playback == TvPlayback.playing && !hero.isConnecting;
}

class _SongLine extends StatelessWidget {
  const _SongLine({required this.song, required this.playing});

  final String song;
  final bool playing;

  @override
  Widget build(BuildContext context) {
    if (song.isEmpty) return const SizedBox(height: 19);
    return SizedBox(
      height: 19,
      child: Row(
        children: [
          TvPlayingBars(
            isPlaying: playing,
            height: 13,
            color: TvColors.primary,
          ),
          const SizedBox(width: 7),
          Expanded(
            child: AnimatedSwitcher(
              duration: TvLook.contentChange,
              layoutBuilder: _Details._topLeft,
              child: Text(
                song,
                key: ValueKey(song),
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(color: Color(0xEBFFFFFF), fontSize: 15.5),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _Buttons extends StatelessWidget {
  const _Buttons({required this.hero});

  final TvHomeHero hero;

  @override
  Widget build(BuildContext context) {
    final actions = hero.actions;
    final station = hero.station!;
    final pauses = hero.playback == TvPlayback.playing &&
        !station.isTv &&
        !station.isPlaylist;
    KeyEventResult Function(TraversalDirection) from(TvHeroControl c) =>
        (to) => actions.onArrow(c, to);
    return Row(
      children: [
        TvCircleButton(
          icon: Icons.fast_rewind_rounded,
          label: 'Postul anterior',
          size: TvLook.heroButtonSide,
          focusNode: hero.focus.previous,
          onPressed: actions.onPrevious,
          onArrow: from(TvHeroControl.previous),
        ),
        const SizedBox(width: TvLook.buttonGap),
        TvCircleButton(
          icon: pauses ? Icons.pause_rounded : Icons.play_arrow_rounded,
          label: _playLabel(station),
          size: TvLook.heroPlaySide,
          isPrimary: true,
          isLoading: hero.isConnecting,
          focusNode: hero.focus.play,
          onPressed: actions.onPlayPause,
          onArrow: from(TvHeroControl.play),
        ),
        const SizedBox(width: TvLook.buttonGap),
        TvCircleButton(
          icon: Icons.fast_forward_rounded,
          label: 'Postul următor',
          size: TvLook.heroButtonSide,
          focusNode: hero.focus.next,
          onPressed: actions.onNext,
          onArrow: from(TvHeroControl.next),
        ),
      ],
    );
  }

  String _playLabel(Station station) {
    if (station.isTv || station.isPlaylist) return 'Deschide';
    return switch (hero.playback) {
      TvPlayback.notCurrent => 'Ascultă',
      TvPlayback.playing => 'Pauză',
      TvPlayback.paused => 'Reia',
    };
  }
}
