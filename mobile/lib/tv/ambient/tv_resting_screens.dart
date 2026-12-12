import 'dart:async';

import 'package:flutter/material.dart';

import '../../types/Station.dart';
import '../../types/playlist_item.dart';
import '../home/tv_home_text.dart';
import '../tv_theme.dart';
import '../widgets/tv_artwork.dart';
import '../widgets/tv_brand_mark.dart';
import '../widgets/tv_marquee_text.dart';
import '../widgets/tv_playing_bars.dart';
import 'tv_ambient_settings.dart';
import 'tv_background_gallery.dart';
import 'tv_daily_verse.dart';
import 'tv_fireplace.dart';
import 'tv_fireplace_views.dart';
import 'tv_gallery_picture.dart';
import 'tv_resting_lyrics.dart';

/// What a resting screen shows of the playback.
class TvRestingNowPlaying {
  const TvRestingNowPlaying({
    required this.station,
    required this.isPlaying,
    this.playlistItem,
    this.heardNow,
  });

  final Station station;
  final bool isPlaying;
  final PlaylistItem? playlistItem;

  /// The instant the listener hears now on the station's timeline, which
  /// the lyrics follow ([TvRestingLyrics]); the live one when null.
  final DateTime Function()? heardNow;
}

/// Where the resting screen's corners stand, as Apple TV's
/// `AmbientLayout` (halved: 960×540 dp).
abstract final class TvRestingLayout {
  /// From the screen's sides.
  static const sideInset = 40.0;
  static const topInset = 30.0;

  /// Under what plays, in the lower left corner, and the photographer's
  /// name in the lower right (and a channel change's flash): as far from
  /// the bottom as from the sides (the user: "move on the screensaver the
  /// credit and the metadata station a bit lower"; the golden ratio's
  /// 65 dp sat high).
  static const bottomInset = sideInset;
}

/// The resting screen, as Apple TV's `AmbientView`: a large landscape
/// picture, the brand top left where the main screen has it, the clock and
/// the date top right, the station and its song bottom left, the
/// photographer bottom right. Everything comes in with [appear]: the
/// picture painted with an alpha, the words faded (small).
///
/// While the fireplace burns it paints no picture: the fire behind the
/// main screen shows through, its chrome slid away (`TvMainScreen`), as a
/// video rests.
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
    final fireplace = TvFireplace.instance;
    return ListenableBuilder(
      listenable: Listenable.merge([gallery, fireplace]),
      builder: (context, _) => Stack(
        fit: StackFit.expand,
        children: [
          if (!fireplace.isShowing)
            TvGalleryPicture(
                url: gallery.current?.sized(TvBackgroundGallery.screenPixels),
                opacity: appear),
          _Shade(appear: appear),
          // Each group of words fades on its own: one fade around them
          // all would be a layer the size of the screen.
          Padding(
            padding: EdgeInsets.fromLTRB(
              TvRestingLayout.sideInset,
              TvRestingLayout.topInset,
              TvRestingLayout.sideInset,
              TvRestingLayout.bottomInset,
            ),
            child: Column(
              children: [
                Align(
                  alignment: Alignment.topRight,
                  child: FadeTransition(opacity: appear, child: const _Clock()),
                ),
                const Spacer(),
                if (nowPlaying case final playing?)
                  TvRestingLyrics(playing: playing, appear: appear),
                Row(
                  crossAxisAlignment: CrossAxisAlignment.end,
                  children: [
                    if (nowPlaying case final playing?)
                      Expanded(
                        child: FadeTransition(
                          opacity: appear,
                          child: _NowPlaying(
                            playing: playing,
                            lyricsNotice: _lyricsNotice(playing),
                          ),
                        ),
                      )
                    else
                      const Spacer(),
                    const SizedBox(width: 24),
                    FadeTransition(
                      opacity: appear,
                      child: _Credit(
                          text: tvFireplaceCredit() ??
                              _photoCredit(gallery.current?.photographer)),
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

  /// "Melodia are versuri" over the song when it has lyrics and
  /// "Versuri pe ecranul de redare" is off.
  static bool _lyricsNotice(TvRestingNowPlaying playing) =>
      !TvAmbientSettings.instance.showsRestingLyrics &&
      TvRestingLyrics.songHasLyrics(playing);
}

/// Over a video shown alone ([overVideo]: the screen resting on it), as
/// Apple TV's `NowPlayingFlash`: when the station or the playlist's item
/// changes while the screen rests (the channel keys, next from the phone,
/// a playlist moving on), what now plays shows in the lower left corner
/// for [shownFor], as a TV names the channel, then fades away. A radio's
/// resting screen names it all the time ([TvRestingScreen]).
///
/// Never when the screen first rests: only a change names it. It takes no
/// focus and no press. The block fades (small); the shade behind it is
/// painted with the flash's alpha, never a layer the width of the screen.
class TvNowPlayingFlash extends StatefulWidget {
  const TvNowPlayingFlash({
    super.key,
    required this.nowPlaying,
    required this.isResting,
    required this.overVideo,
  });

  final TvRestingNowPlaying? nowPlaying;

  /// The screen rests: a change now is one to name.
  final bool isResting;

  /// Only the video shows: where the flash appears.
  final bool overVideo;

  static const shownFor = Duration(seconds: 5);
  static const _fade = Duration(milliseconds: 600);

  /// The lower edge's shade, from clear to 75 % black.
  static const _shadeHeight = 240.0;

  @override
  State<TvNowPlayingFlash> createState() => _TvNowPlayingFlashState();
}

class _TvNowPlayingFlashState extends State<TvNowPlayingFlash>
    with SingleTickerProviderStateMixin {
  late final _shown = AnimationController(
    vsync: this,
    duration: TvNowPlayingFlash._fade,
  );
  Timer? _away;

  /// A change while resting not named yet: a radio's resting screen turns
  /// to the video's a moment after the station changed.
  bool _due = false;

  static (Object?, Object?) _playing(TvRestingNowPlaying? playing) =>
      (playing?.station.id, playing?.playlistItem?.id);

  @override
  void didUpdateWidget(TvNowPlayingFlash old) {
    super.didUpdateWidget(old);
    final changed = _playing(old.nowPlaying) != _playing(widget.nowPlaying);
    if (!widget.isResting) {
      _due = false;
      _hide();
      return;
    }
    if (changed && widget.nowPlaying != null) _due = true;
    if (!widget.overVideo) {
      _hide();
    } else if (_due) {
      _due = false;
      _show();
    }
  }

  void _show() {
    _away?.cancel();
    _shown.forward();
    _away = Timer(TvNowPlayingFlash.shownFor, _hide);
  }

  void _hide() {
    _away?.cancel();
    _shown.reverse();
  }

  @override
  void dispose() {
    _away?.cancel();
    _shown.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final playing = widget.nowPlaying;
    return IgnorePointer(
      child: AnimatedBuilder(
        animation: _shown,
        builder: (context, _) {
          final a = Curves.easeInOut.transform(_shown.value);
          if (a <= 0 || playing == null) return const SizedBox.shrink();
          return Stack(
            fit: StackFit.expand,
            children: [
              Positioned(
                left: 0,
                right: 0,
                bottom: 0,
                height: TvNowPlayingFlash._shadeHeight,
                child: DecoratedBox(
                  decoration: BoxDecoration(
                    gradient: LinearGradient(
                      begin: Alignment.topCenter,
                      end: Alignment.bottomCenter,
                      colors: [
                        Colors.transparent,
                        Colors.black.withValues(alpha: 0.75 * a),
                      ],
                    ),
                  ),
                ),
              ),
              Positioned(
                left: TvRestingLayout.sideInset,
                right: TvRestingLayout.sideInset,
                bottom: TvRestingLayout.bottomInset,
                child: Opacity(
                  opacity: a,
                  child: _NowPlaying(playing: playing),
                ),
              ),
            ],
          );
        },
      ),
    );
  }
}

/// The verse of the day over a picture, after a while with nothing played
/// and nothing pressed (Apple TV's `DailyVerseView`).
///
/// In the lower left corner, the station heard last, in focus: OK plays it
/// and the verse gives way to its playing screen ([TvPlayLastStation]).
class TvVerseScreen extends StatelessWidget {
  const TvVerseScreen({
    super.key,
    required this.appear,
    this.lastStation,
    this.onPlayLast,
  });

  final Animation<double> appear;

  /// The station heard last; none before the first one plays.
  final Station? lastStation;
  final VoidCallback? onPlayLast;

  @override
  Widget build(BuildContext context) {
    final verse = TvDailyVerse.instance.verse;
    final gallery = TvBackgroundGallery.instance;
    final url = switch (TvAmbientSettings.instance.verseBackground) {
      TvVerseBackground.versePicture when verse?.imageUrl != null =>
        verse!.imageUrl,
      TvVerseBackground.anyPicture =>
        gallery.anyPicture()?.sized(TvBackgroundGallery.screenPixels),
      _ => gallery.current?.sized(TvBackgroundGallery.screenPixels),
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
        if (lastStation case final station?)
          Positioned(
            left: TvRestingLayout.sideInset,
            bottom: TvRestingLayout.bottomInset,
            child: FadeTransition(
              opacity: appear,
              child: TvPlayLastStation(station: station, onPlay: onPlayLast),
            ),
          ),
        // Dimmed all over already: no shade of its own.
        TvBrandInCorner(opacity: appear),
        TvNightDim(appear: appear),
      ],
    );
  }
}

/// The station heard last, on the verse of the day: its logo, its name and
/// a play symbol, black on a white capsule, as a control in focus. It is
/// the screen's only control: the resting screen takes OK for it
/// (`TvIdleLayer`), any other press wakes the screen (the user: "on the
/// Bible verse, display in the bottom left corner a way to open the last
/// played station and that to be focused, on tap it will start it's
/// playback"). Apple TV's verse has the same.
class TvPlayLastStation extends StatelessWidget {
  const TvPlayLastStation({super.key, required this.station, this.onPlay});

  final Station station;
  final VoidCallback? onPlay;

  static const _logoSide = 34.0;
  static const _height = _logoSide + 14;

  @override
  Widget build(BuildContext context) {
    final String name = station.title;
    final logo = TvArtwork.logo(station);
    return Semantics(
      button: true,
      focused: true,
      label: 'Ascultă $name',
      onTap: onPlay,
      excludeSemantics: true,
      child: GestureDetector(
        onTap: onPlay,
        child: Container(
          height: _height,
          padding: const EdgeInsets.fromLTRB(7, 7, 16, 7),
          decoration: BoxDecoration(
            color: Colors.white,
            borderRadius: BorderRadius.circular(_height / 2),
            boxShadow: const [
              BoxShadow(
                  color: Color(0x66000000), blurRadius: 20, offset: Offset(0, 8)),
            ],
          ),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              ClipRRect(
                borderRadius: BorderRadius.circular(_logoSide / 2),
                child: SizedBox.square(
                  dimension: _logoSide,
                  child: logo == null
                      ? const ColoredBox(color: TvColors.surfaceVariant)
                      : Image(image: logo, fit: BoxFit.cover),
                ),
              ),
              const SizedBox(width: 10),
              ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 280),
                child: Text(
                  name,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                    color: Colors.black,
                    fontSize: 15,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ),
              const SizedBox(width: 8),
              const Icon(Icons.play_arrow_rounded,
                  color: Colors.black, size: 24),
            ],
          ),
        ),
      ),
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
  const _NowPlaying({required this.playing, this.lyricsNotice = false});

  final TvRestingNowPlaying playing;

  /// "Melodia are versuri" over the song ([TvRestingLyricsNotice]).
  final bool lyricsNotice;

  static const artworkSide = 110.0;

  @override
  Widget build(BuildContext context) {
    final station = playing.station;
    final item = playing.playlistItem;
    // The artist's line, the song's and the station's, always, the first
    // two empty without a song: nothing moves when a song starts or ends.
    final song = TvHomeText.song(station);
    final title = item?.title ?? song.title;
    final artist = station.isPlaylist ? '' : song.artist;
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
          child: _Artwork(station: station, item: item),
        ),
        const SizedBox(width: 16),
        Expanded(
          child: AnimatedSwitcher(
            duration: const Duration(milliseconds: 400),
            child: _SongAndStation(
                key: ValueKey('$title/$artist'),
                station: station.title as String,
                listeners: (station.totalListeners as int?) ?? 0,
                title: title,
                artist: artist,
                isPlaying: playing.isPlaying,
                lyricsNotice: lyricsNotice),
          ),
        ),
      ],
    );
  }
}

/// The station's logo at once, then a playlist item's picture or the
/// song's once loaded ([TvArtwork]).
class _Artwork extends StatelessWidget {
  const _Artwork({required this.station, required this.item});

  final Station station;
  final PlaylistItem? item;

  @override
  Widget build(BuildContext context) {
    // The cards' size: the song's picture comes from memory.
    return TvArtwork(
      key: ValueKey(station.id),
      station: station,
      itemPicture: item?.thumbnailUrl,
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
    this.lyricsNotice = false,
  });

  final String station;

  /// Who listens, after the name as on the player; no stars here.
  final int listeners;
  final String title;
  final String artist;
  final bool isPlaying;

  /// Over the lines, beside the picture's upper half: the lines stand
  /// where they were.
  final bool lyricsNotice;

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
        if (lyricsNotice) ...[
          const TvRestingLyricsNotice(),
          const SizedBox(height: 7),
        ],
        // Too long, a line ends in "…" and now and then slides to its end;
        // the song's later, so the two don't move together. Laid out also
        // when empty (blank), so the block keeps its height and the lines
        // their place, as Apple TV's: the artist, the song, the station.
        TvMarqueeText(TvHomeText.keepsLine(artist),
            truncatesAtRest: true,
            style: const TextStyle(
              color: Color(0xD9FFFFFF),
              fontSize: 14,
              shadows: _textShadow,
            )),
        TvMarqueeText(TvHomeText.keepsLine(title),
            truncatesAtRest: true,
            startDelay: const Duration(seconds: 6),
            style: const TextStyle(
              color: Colors.white,
              fontSize: 22,
              fontWeight: FontWeight.w800,
              shadows: _textShadow,
            )),
        const SizedBox(height: 4),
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
      ],
    );
  }
}

/// "Foto: … · Unsplash", as the Unsplash License asks politely.
String? _photoCredit(String? photographer) =>
    photographer == null || photographer.isEmpty
        ? null
        : 'Foto: $photographer · Unsplash';

/// What shows behind, credited: the picture's photographer or the fire's
/// videographer.
class _Credit extends StatelessWidget {
  const _Credit({required this.text});

  final String? text;

  @override
  Widget build(BuildContext context) {
    final text = this.text;
    if (text == null) return const SizedBox.shrink();
    return Text(text,
        style: const TextStyle(
          color: Color(0x99FFFFFF),
          fontSize: 8.5,
          fontWeight: FontWeight.w500,
          shadows: _textShadow,
        ));
  }
}
