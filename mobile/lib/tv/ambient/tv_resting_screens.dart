import 'dart:async';

import 'package:flutter/material.dart';

import '../../types/Station.dart';
import '../../types/playlist_item.dart';
import '../tv_theme.dart';
import '../widgets/tv_brand_mark.dart';
import '../widgets/tv_marquee_text.dart';
import '../widgets/tv_playing_bars.dart';
import 'tv_ambient_settings.dart';
import 'tv_background_gallery.dart';
import 'tv_daily_verse.dart';
import 'tv_gallery_picture.dart';

/// What a resting screen shows of the playback.
class TvRestingNowPlaying {
  const TvRestingNowPlaying({
    required this.station,
    required this.isPlaying,
    this.playlistItem,
  });

  final Station station;
  final bool isPlaying;
  final PlaylistItem? playlistItem;
}

/// The resting screen, as Apple TV's `AmbientView`: a large landscape
/// picture, the brand top left where the main screen has it, the clock and
/// the date top right, the station and its song bottom left, the
/// photographer bottom right. Everything comes in with [appear]: the
/// picture painted with an alpha, the words faded (small).
class TvRestingScreen extends StatelessWidget {
  const TvRestingScreen({
    super.key,
    required this.appear,
    required this.nowPlaying,
  });

  final Animation<double> appear;
  final TvRestingNowPlaying? nowPlaying;

  @override
  Widget build(BuildContext context) {
    final gallery = TvBackgroundGallery.instance;
    return ListenableBuilder(
      listenable: gallery,
      builder: (context, _) => Stack(
        fit: StackFit.expand,
        children: [
          TvGalleryPicture(url: gallery.current?.sized(1920), opacity: appear),
          _Shade(appear: appear),
          // Each group of words fades on its own: one fade around them
          // all would be a layer the size of the screen.
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 40, vertical: 30),
            child: Column(
              children: [
                Align(
                  alignment: Alignment.topRight,
                  child: FadeTransition(opacity: appear, child: const _Clock()),
                ),
                const Spacer(),
                Row(
                  crossAxisAlignment: CrossAxisAlignment.end,
                  children: [
                    if (nowPlaying case final playing?)
                      Expanded(
                        child: FadeTransition(
                          opacity: appear,
                          child: _NowPlaying(playing: playing),
                        ),
                      )
                    else
                      const Spacer(),
                    const SizedBox(width: 24),
                    FadeTransition(
                      opacity: appear,
                      child:
                          _Credit(photographer: gallery.current?.photographer),
                    ),
                  ],
                ),
              ],
            ),
          ),
          TvBrandInCorner(opacity: appear),
          TvNightDim(appear: appear),
        ],
      ),
    );
  }
}

/// The verse of the day over a picture, after a while with nothing played
/// and nothing pressed (Apple TV's `DailyVerseView`).
class TvVerseScreen extends StatelessWidget {
  const TvVerseScreen({super.key, required this.appear});

  final Animation<double> appear;

  @override
  Widget build(BuildContext context) {
    final verse = TvDailyVerse.instance.verse;
    final gallery = TvBackgroundGallery.instance;
    final url = switch (TvAmbientSettings.instance.verseBackground) {
      TvVerseBackground.versePicture when verse?.imageUrl != null =>
        verse!.imageUrl,
      TvVerseBackground.anyPicture => gallery.anyPicture()?.sized(1920),
      _ => gallery.current?.sized(1920),
    };
    return Stack(
      fit: StackFit.expand,
      children: [
        TvGalleryPicture(url: url, opacity: appear),
        AnimatedBuilder(
          animation: appear,
          builder: (context, _) => ColoredBox(
              color: Colors.black.withValues(alpha: 0.45 * appear.value)),
        ),
        Center(
          child: FadeTransition(
            opacity: appear,
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 110),
              child: verse == null
                  ? const _Clock()
                  : Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        const Text(
                          'VERSETUL ZILEI',
                          style: TextStyle(
                            color: TvLook.primaryBright,
                            fontSize: 12,
                            fontWeight: FontWeight.w700,
                            letterSpacing: 2,
                          ),
                        ),
                        const SizedBox(height: 16),
                        Text(
                          '„${verse.text}”',
                          textAlign: TextAlign.center,
                          style: const TextStyle(
                            color: Colors.white,
                            fontSize: 26,
                            fontWeight: FontWeight.w600,
                            height: 1.4,
                            shadows: _textShadow,
                          ),
                        ),
                        const SizedBox(height: 16),
                        Text(
                          [verse.reference, verse.translation]
                              .where((s) => s.isNotEmpty)
                              .join(' · '),
                          style: const TextStyle(
                            color: Color(0xD9FFFFFF),
                            fontSize: 15,
                            shadows: _textShadow,
                          ),
                        ),
                      ],
                    ),
            ),
          ),
        ),
        // Dimmed all over already: no shade of its own.
        TvBrandInCorner(opacity: appear),
        TvNightDim(appear: appear),
      ],
    );
  }
}

const _textShadow = [Shadow(color: Color(0x80000000), blurRadius: 12)];

/// The night hours over a resting screen, as Apple TV's `nightDimmed`:
/// black at the chosen darkness ("Întunecare") over all of it. Only the
/// resting screens: never the screens the listener moves around in.
/// Painted with the screen's alpha, never a layer.
class TvNightDim extends StatelessWidget {
  const TvNightDim({super.key, required this.appear});

  final Animation<double> appear;

  @override
  Widget build(BuildContext context) {
    final night = TvNightModes.instance;
    return IgnorePointer(
      child: ListenableBuilder(
        listenable: night,
        builder: (context, _) => TweenAnimationBuilder<double>(
          tween: Tween(end: night.isNightTime ? night.nightDim : 0),
          // The night hours begin and end slowly.
          duration: const Duration(seconds: 2),
          curve: Curves.easeInOut,
          builder: (context, dim, _) => AnimatedBuilder(
            animation: appear,
            builder: (context, _) {
              final alpha = dim * appear.value;
              return alpha <= 0
                  ? const SizedBox.shrink()
                  : ColoredBox(color: Colors.black.withValues(alpha: alpha));
            },
          ),
        ),
      ),
    );
  }
}

/// The shade that keeps the words legible on any picture, painted with
/// the screen's alpha.
class _Shade extends StatelessWidget {
  const _Shade({required this.appear});

  final Animation<double> appear;

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: appear,
      builder: (context, _) {
        final a = appear.value;
        return Stack(
          fit: StackFit.expand,
          children: [
            DecoratedBox(
              decoration: BoxDecoration(
                gradient: LinearGradient(
                  begin: Alignment.topCenter,
                  end: Alignment.bottomCenter,
                  colors: [
                    Colors.transparent,
                    Colors.transparent,
                    Colors.black.withValues(alpha: 0.75 * a),
                  ],
                ),
              ),
            ),
            DecoratedBox(
              decoration: BoxDecoration(
                gradient: RadialGradient(
                  center: Alignment.topRight,
                  radius: 0.9,
                  colors: [
                    Colors.black.withValues(alpha: 0.55 * a),
                    Colors.transparent,
                  ],
                ),
              ),
            ),
            // The brand's, so it reads on bright pictures.
            DecoratedBox(
              decoration: BoxDecoration(
                gradient: RadialGradient(
                  center: Alignment.topLeft,
                  radius: 0.55,
                  colors: [
                    Colors.black.withValues(alpha: 0.45 * a),
                    Colors.transparent,
                  ],
                ),
              ),
            ),
          ],
        );
      },
    );
  }
}

class _Clock extends StatefulWidget {
  const _Clock();

  @override
  State<_Clock> createState() => _ClockState();
}

class _ClockState extends State<_Clock> {
  Timer? _tick;
  DateTime _now = DateTime.now();

  static const _days = [
    'Luni', 'Marți', 'Miercuri', 'Joi', 'Vineri', 'Sâmbătă', 'Duminică', //
  ];
  static const _months = [
    'ianuarie', 'februarie', 'martie', 'aprilie', 'mai', 'iunie', 'iulie',
    'august', 'septembrie', 'octombrie', 'noiembrie', 'decembrie', //
  ];

  @override
  void initState() {
    super.initState();
    _schedule();
  }

  void _schedule() {
    final next =
        DateTime(_now.year, _now.month, _now.day, _now.hour, _now.minute + 1);
    _tick = Timer(next.difference(DateTime.now()), () {
      if (!mounted) return;
      setState(() => _now = DateTime.now());
      _schedule();
    });
  }

  @override
  void dispose() {
    _tick?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final time = '${_now.hour.toString().padLeft(2, '0')}:'
        '${_now.minute.toString().padLeft(2, '0')}';
    final day = '${_days[_now.weekday - 1]}, ${_now.day} '
        '${_months[_now.month - 1]}';
    return Column(
      crossAxisAlignment: CrossAxisAlignment.end,
      mainAxisSize: MainAxisSize.min,
      children: [
        Text(time,
            style: const TextStyle(
              color: Colors.white,
              fontSize: 44,
              fontWeight: FontWeight.w600,
              fontFeatures: [FontFeature.tabularFigures()],
              shadows: _textShadow,
            )),
        Text(day,
            style: const TextStyle(
              color: Color(0xCCFFFFFF),
              fontSize: 13,
              fontWeight: FontWeight.w500,
              shadows: _textShadow,
            )),
      ],
    );
  }
}

class _NowPlaying extends StatelessWidget {
  const _NowPlaying({required this.playing});

  final TvRestingNowPlaying playing;

  static const artworkSide = 110.0;

  @override
  Widget build(BuildContext context) {
    final station = playing.station;
    final item = playing.playlistItem;
    final title = item?.title ??
        (station.songTitle.isNotEmpty ? station.songTitle : station.title);
    final artist = station.isPlaylist ? '' : station.songArtist;
    final namesOnlyStation = artist.isEmpty &&
        title.toLowerCase() == (station.title as String).toLowerCase();
    return Row(
      crossAxisAlignment: CrossAxisAlignment.end,
      children: [
        Container(
          width: artworkSide,
          height: artworkSide,
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(9),
            boxShadow: const [
              BoxShadow(
                  color: Color(0x80000000),
                  blurRadius: 20,
                  offset: Offset(0, 8)),
            ],
          ),
          clipBehavior: Clip.antiAlias,
          child: station.displayThumbnail(cacheWidth: 260),
        ),
        const SizedBox(width: 16),
        Expanded(
          child: AnimatedSwitcher(
            duration: const Duration(milliseconds: 400),
            child: namesOnlyStation
                ? _StationAlone(
                    key: ValueKey('s-${station.id}'),
                    name: station.title as String,
                    isPlaying: playing.isPlaying)
                : _SongAndStation(
                    key: ValueKey('$title/$artist'),
                    station: station.title as String,
                    listeners: (station.totalListeners as int?) ?? 0,
                    title: title,
                    artist: artist,
                    isPlaying: playing.isPlaying),
          ),
        ),
      ],
    );
  }
}

class _StationAlone extends StatelessWidget {
  const _StationAlone({super.key, required this.name, required this.isPlaying});

  final String name;
  final bool isPlaying;

  @override
  Widget build(BuildContext context) {
    // As tall as the artwork: the name alone stands in its middle, as on
    // Apple TV, not on its bottom edge as a song's lines do.
    return SizedBox(
      height: _NowPlaying.artworkSide,
      child: Row(
        children: [
          Flexible(
            child: Text(name,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(
                  color: Colors.white,
                  fontSize: 28,
                  fontWeight: FontWeight.w800,
                  shadows: _textShadow,
                )),
          ),
          const SizedBox(width: 10),
          TvPlayingBars(isPlaying: isPlaying, height: 15),
        ],
      ),
    );
  }
}

class _SongAndStation extends StatelessWidget {
  const _SongAndStation({
    super.key,
    required this.station,
    required this.listeners,
    required this.title,
    required this.artist,
    required this.isPlaying,
  });

  final String station;

  /// Who listens, after the name as on the player; no stars here.
  final int listeners;
  final String title;
  final String artist;
  final bool isPlaying;

  static const _stationStyle = TextStyle(
    color: Color(0xD9FFFFFF),
    fontSize: 10,
    fontWeight: FontWeight.w700,
    letterSpacing: 1,
    shadows: _textShadow,
  );

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: [
        Row(
          children: [
            Text(station.toUpperCase(), style: _stationStyle),
            if (listeners > 0) ...[
              const SizedBox(width: 8),
              const Icon(Icons.headphones_rounded,
                  size: 10.5, color: Color(0xD9FFFFFF)),
              const SizedBox(width: 3),
              Text('$listeners',
                  style: _stationStyle.copyWith(letterSpacing: 0)),
            ],
            // The paused badge after the line: before it, it moved it.
            const SizedBox(width: 8),
            TvPlayingBars(isPlaying: isPlaying, height: 10),
          ],
        ),
        const SizedBox(height: 4),
        TvMarqueeText(title,
            style: const TextStyle(
              color: Colors.white,
              fontSize: 22,
              fontWeight: FontWeight.w800,
              shadows: _textShadow,
            )),
        if (artist.isNotEmpty)
          Text(artist,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(
                color: Color(0xD9FFFFFF),
                fontSize: 14,
                shadows: _textShadow,
              )),
      ],
    );
  }
}

class _Credit extends StatelessWidget {
  const _Credit({required this.photographer});

  final String? photographer;

  @override
  Widget build(BuildContext context) {
    final name = photographer;
    if (name == null || name.isEmpty) return const SizedBox.shrink();
    return Text('Foto: $name · Unsplash',
        style: const TextStyle(
          color: Color(0x99FFFFFF),
          fontSize: 8.5,
          fontWeight: FontWeight.w500,
          shadows: _textShadow,
        ));
  }
}
