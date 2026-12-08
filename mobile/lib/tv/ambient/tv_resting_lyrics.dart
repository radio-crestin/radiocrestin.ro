import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../../services/song_lyrics_service.dart';
import '../../widgets/snapshot_fade_transition.dart';
import 'tv_ambient_settings.dart';
import 'tv_resting_screens.dart';

/// Which synced lines the resting screen shows, as Apple TV's
/// `LyricsWindow`: five, the one just sung, the one being sung, and the
/// three to come, moving down the song a line at a time.
abstract final class TvLyricsWindow {
  /// Lines shown above the sung one.
  static const before = 1;

  /// Lines shown under it.
  static const after = 3;

  /// The first line shown and the one after the last, while [current] is
  /// sung. In the introduction (null) the first lines, waiting; past the
  /// last line, the last ones.
  static (int, int) lines(int? current, int count) {
    if (count <= 0) return (0, 0);
    if (current == null) return (0, math.min(count, after + 1));
    final sung = current.clamp(0, count - 1);
    return (math.max(0, sung - before), math.min(count, sung + after + 1));
  }

  /// How far [index] stands from the sung line: 0 for it, 1 for the next,
  /// -1 for the one just sung. In the introduction the first line is next.
  static int distance(int index, int? current) => index - (current ?? -1);

  /// How bright a line is at [distance]: the sung one fully, the next ones
  /// fading the further they are, the one sung dim.
  static double alpha(int distance) => switch (distance) {
        0 => 1,
        1 => 0.6,
        2 => 0.4,
        -1 => 0.35,
        _ => 0.28,
      };
}

/// The heard song's lyrics on the resting screen, above what plays, as
/// Apple TV's `AmbientLyrics`, while "Versuri pe ecranul de redare" is on.
///
/// Synced lyrics show as a window of five lines that moves down the song
/// as the listener hears it ([TvLyricsWindow]): the line sung large and
/// bright, the next ones fading, the one just sung dim. Lyrics without
/// times show a verse at a time, the next every [verseInterval]. They come
/// in once loaded, from the app's one store ([SongLyricsStore], one fetch a
/// song), and fade out and in with the song, as an image of themselves.
/// Nothing for a song without lyrics; its place stays, empty.
class TvRestingLyrics extends StatefulWidget {
  const TvRestingLyrics({
    super.key,
    required this.playing,
    required this.appear,
  });

  final TvRestingNowPlaying playing;

  /// The resting screen coming in.
  final Animation<double> appear;

  /// Five lines, the sung one larger.
  static const height = 180.0;

  /// Above what plays.
  static const gap = 28.0;

  /// Clear of the clock's column.
  static const maxWidth = 620.0;

  /// Long enough to read a verse from the sofa.
  static const verseInterval = Duration(seconds: 9);

  /// Whether [playing]'s song has lyrics for the resting screen: a radio's
  /// song (a playlist and a TV have none, and a video rests alone).
  static bool songHasLyrics(TvRestingNowPlaying? playing) =>
      playing != null && SongLyricsStore.hasLyrics(playing.station);

  @override
  State<TvRestingLyrics> createState() => _TvRestingLyricsState();
}

class _TvRestingLyricsState extends State<TvRestingLyrics> {
  final _store = SongLyricsStore.instance;
  final _settings = TvAmbientSettings.instance;

  @override
  void initState() {
    super.initState();
    _store.addListener(_changed);
    _settings.addListener(_changed);
    _load();
  }

  @override
  void didUpdateWidget(TvRestingLyrics old) {
    super.didUpdateWidget(old);
    if (old.playing.station.songId != widget.playing.station.songId) _load();
  }

  @override
  void dispose() {
    _store.removeListener(_changed);
    _settings.removeListener(_changed);
    super.dispose();
  }

  void _changed() {
    _load();
    if (mounted) setState(() {});
  }

  bool get _isShown =>
      _settings.showsRestingLyrics &&
      TvRestingLyrics.songHasLyrics(widget.playing);

  /// Fetches the song's lyrics once; the lyrics button may have already.
  void _load() {
    if (_isShown) unawaited(_store.load(widget.playing.station.songId));
  }

  /// What shows once the song's lyrics are loaded: its timed lines when
  /// the song's start is known, else its verses.
  _Words? get _words {
    if (!_isShown) return null;
    final station = widget.playing.station;
    final entry = _store.entryFor(station.songId);
    if (entry is! LyricsLoaded || entry.lyrics.isEmpty) return null;
    final lyrics = entry.lyrics;
    final start = station.songStartedAt;
    if (lyrics.synced.isNotEmpty && start != null) {
      return _SyncedWords(lyrics.synced, start);
    }
    final verses = lyrics.verses;
    return verses.isEmpty ? null : _VerseWords(verses);
  }

  @override
  Widget build(BuildContext context) {
    final words = _words;
    final heardNow = widget.playing.heardNow ?? DateTime.now;
    final Widget content = switch (words) {
      _SyncedWords(:final lines, :final songStart) => _SyncedLyrics(
          lines: lines, songStart: songStart, heardNow: heardNow),
      _VerseWords(:final verses) => _Verses(
          verses: verses,
          songStart: widget.playing.station.songStartedAt,
          heardNow: heardNow),
      null => const SizedBox.expand(),
    };
    return Padding(
      padding: const EdgeInsets.only(bottom: TvRestingLyrics.gap),
      child: SizedBox(
        height: TvRestingLyrics.height,
        child: Stack(
          clipBehavior: Clip.none,
          children: [
            _LyricsShade(appear: widget.appear, isShown: words != null),
            Align(
              alignment: Alignment.topLeft,
              child: ConstrainedBox(
                constraints:
                    const BoxConstraints(maxWidth: TvRestingLyrics.maxWidth),
                // The lines move on their own: the picture under them is
                // not painted again with them.
                child: RepaintBoundary(
                  child: FadeTransition(
                    opacity: widget.appear,
                    child: AnimatedSwitcher(
                      duration: const Duration(milliseconds: 900),
                      transitionBuilder: (child, animation) =>
                          SnapshotFadeTransition(
                              opacity: animation, child: child),
                      layoutBuilder: (current, previous) => Stack(
                        fit: StackFit.expand,
                        children: [...previous, if (current != null) current],
                      ),
                      child: KeyedSubtree(
                        key: ValueKey(
                            '${widget.playing.station.songId}-${words?.kind}'),
                        child: content,
                      ),
                    ),
                  ),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

sealed class _Words {
  const _Words();

  String get kind;
}

class _SyncedWords extends _Words {
  const _SyncedWords(this.lines, this.songStart);

  final List<LyricLine> lines;
  final DateTime songStart;

  @override
  String get kind => 'synced';
}

class _VerseWords extends _Words {
  const _VerseWords(this.verses);

  final List<String> verses;

  @override
  String get kind => 'verses';
}

const _move = Duration(milliseconds: 700);
const _moveCurve = Curves.easeInOutCubic;

// MARK: - Synced

/// The window of lines around the one sung. Each line slides from its
/// place to the next and grows or shrinks as it comes; the line leaving at
/// the top and the one coming at the bottom fade, painted with an alpha.
class _SyncedLyrics extends StatefulWidget {
  const _SyncedLyrics({
    required this.lines,
    required this.songStart,
    required this.heardNow,
  });

  final List<LyricLine> lines;
  final DateTime songStart;

  /// The instant the listener hears now on the station's timeline: it
  /// follows the buffer and the pauses.
  final DateTime Function() heardNow;

  /// A line's height, the sung one's and the others'.
  static const sungHeight = 36.0;
  static const lineHeight = 24.0;
  static const spacing = 8.0;

  @override
  State<_SyncedLyrics> createState() => _SyncedLyricsState();
}

class _SyncedLyricsState extends State<_SyncedLyrics> {
  Timer? _clock;

  /// The line being sung; null in the introduction.
  int? _current;

  @override
  void initState() {
    super.initState();
    _current = _lineNow();
    _clock = Timer.periodic(const Duration(milliseconds: 200), (_) => _tick());
  }

  @override
  void dispose() {
    _clock?.cancel();
    super.dispose();
  }

  int? _lineNow() => LyricsTiming.currentLine(
      widget.heardNow().difference(widget.songStart), widget.lines);

  /// Reads which line is sung five times a second.
  void _tick() {
    final line = _lineNow();
    if (line != _current) setState(() => _current = line);
  }

  @override
  Widget build(BuildContext context) {
    return Stack(
      clipBehavior: Clip.none,
      children: [
        for (final line in _placed())
          AnimatedPositioned(
            key: ValueKey(line.index),
            duration: _move,
            curve: _moveCurve,
            left: 0,
            right: 0,
            top: line.top,
            height: line.height,
            child: TvRestingLyricLine(
              text: widget.lines[line.index].text,
              isSung: line.index == _current,
              alpha: line.alpha,
            ),
          ),
      ],
    );
  }

  /// Where each line stands: the window's from the top, the sung one
  /// taller; and one line more on each side, unseen, so the one leaving
  /// slides out of sight above and the one coming slides in from below.
  List<({int index, double top, double height, double alpha})> _placed() {
    final count = widget.lines.length;
    final (first, end) = TvLyricsWindow.lines(_current, count);
    const spacing = _SyncedLyrics.spacing;
    final placed = <({int index, double top, double height, double alpha})>[
      if (first > 0)
        (
          index: first - 1,
          top: -(_SyncedLyrics.lineHeight + spacing),
          height: _SyncedLyrics.lineHeight,
          alpha: 0,
        ),
    ];
    var top = 0.0;
    for (var i = first; i < math.min(count, end + 1); i++) {
      final height = i == _current
          ? _SyncedLyrics.sungHeight
          : _SyncedLyrics.lineHeight;
      final alpha =
          i < end ? TvLyricsWindow.alpha(TvLyricsWindow.distance(i, _current)) : 0.0;
      placed.add((index: i, top: top, height: height, alpha: alpha));
      top += height + spacing;
    }
    return placed;
  }
}

/// One line of the resting screen's window; a pause in the singing shows
/// as a note. Its size and brightness move with the song, painted, never
/// an opacity layer; a long line shrinks to stay on one.
class TvRestingLyricLine extends StatelessWidget {
  const TvRestingLyricLine({
    super.key,
    required this.text,
    required this.isSung,
    required this.alpha,
  });

  final String text;

  /// The line being sung, large.
  final bool isSung;
  final double alpha;

  @override
  Widget build(BuildContext context) {
    return AnimatedDefaultTextStyle(
      duration: _move,
      curve: _moveCurve,
      style: TextStyle(
        color: Colors.white.withValues(alpha: alpha),
        fontSize: isSung ? 29 : 19,
        fontWeight: FontWeight.w700,
        height: 1.2,
        shadows: [
          Shadow(
              color: Colors.black.withValues(alpha: 0.55 * alpha),
              blurRadius: 10),
        ],
      ),
      child: FittedBox(
        fit: BoxFit.scaleDown,
        alignment: Alignment.centerLeft,
        child: Text(text.isEmpty ? '♪' : text, maxLines: 1, softWrap: false),
      ),
    );
  }
}

// MARK: - Verses

/// Lyrics without times: a verse at a time, the next one fading in every
/// [TvRestingLyrics.verseInterval], from the first again after the last.
/// They follow the song's time when it is known, else the rest's.
class _Verses extends StatefulWidget {
  const _Verses({
    required this.verses,
    required this.songStart,
    required this.heardNow,
  });

  final List<String> verses;
  final DateTime? songStart;
  final DateTime Function() heardNow;

  /// The verse shown [elapsed] into the song (or into the rest).
  static int verseAt(Duration elapsed, int count) {
    if (count <= 0 || elapsed.isNegative) return 0;
    return (elapsed.inMilliseconds ~/
            TvRestingLyrics.verseInterval.inMilliseconds) %
        count;
  }

  @override
  State<_Verses> createState() => _VersesState();
}

class _VersesState extends State<_Verses> {
  final _shownSince = DateTime.now();
  Timer? _clock;
  int _verse = 0;

  @override
  void initState() {
    super.initState();
    _verse = _verseNow();
    _clock = Timer.periodic(const Duration(seconds: 1), (_) {
      final verse = _verseNow();
      if (verse != _verse) setState(() => _verse = verse);
    });
  }

  @override
  void dispose() {
    _clock?.cancel();
    super.dispose();
  }

  int _verseNow() {
    final start = widget.songStart;
    final elapsed = start == null
        ? DateTime.now().difference(_shownSince)
        : widget.heardNow().difference(start);
    return _Verses.verseAt(elapsed, widget.verses.length);
  }

  @override
  Widget build(BuildContext context) {
    final verse = widget.verses[_verse];
    final lines = '\n'.allMatches(verse).length + 1;
    return AnimatedSwitcher(
      duration: const Duration(milliseconds: 1200),
      transitionBuilder: (child, animation) =>
          SnapshotFadeTransition(opacity: animation, child: child),
      layoutBuilder: (current, previous) => Stack(
        alignment: Alignment.centerLeft,
        children: [...previous, if (current != null) current],
      ),
      child: Text(
        verse,
        key: ValueKey(_verse),
        maxLines: 8,
        overflow: TextOverflow.ellipsis,
        style: TextStyle(
          color: Colors.white,
          // A long verse a little smaller, to stay whole.
          fontSize: lines <= 5 ? 20 : math.max(14, 100 / lines),
          fontWeight: FontWeight.w700,
          height: 1.4,
          shadows: const [Shadow(color: Color(0x8C000000), blurRadius: 10)],
        ),
      ),
    );
  }
}

// MARK: - Shade and notice

/// A soft dark glow behind the words, so they read on a bright picture;
/// painted with the screen's alpha, and only while words show.
class _LyricsShade extends StatelessWidget {
  const _LyricsShade({required this.appear, required this.isShown});

  final Animation<double> appear;
  final bool isShown;

  @override
  Widget build(BuildContext context) {
    return Positioned(
      left: -TvRestingLayout.sideInset,
      top: -70,
      width: 820,
      height: TvRestingLyrics.height + 140,
      child: IgnorePointer(
        child: TweenAnimationBuilder<double>(
          tween: Tween(end: isShown ? 1 : 0),
          duration: const Duration(milliseconds: 900),
          curve: Curves.easeInOut,
          builder: (context, shown, _) => AnimatedBuilder(
            animation: appear,
            builder: (context, _) {
              final a = shown * appear.value;
              if (a <= 0) return const SizedBox.shrink();
              return DecoratedBox(
                decoration: BoxDecoration(
                  gradient: RadialGradient(
                    center: const Alignment(-0.35, 0),
                    radius: 0.75,
                    colors: [
                      Colors.black.withValues(alpha: 0.55 * a),
                      Colors.black.withValues(alpha: 0.3 * a),
                      Colors.transparent,
                    ],
                  ),
                ),
              );
            },
          ),
        ),
      ),
    );
  }
}

/// "Melodia are versuri", over the song on the resting screen while
/// "Versuri pe ecranul de redare" is off: the lyrics open from the
/// station's page.
class TvRestingLyricsNotice extends StatelessWidget {
  const TvRestingLyricsNotice({super.key});

  static const _ink = Color(0xEBFFFFFF);

  @override
  Widget build(BuildContext context) {
    return DecoratedBox(
      decoration: BoxDecoration(
        color: const Color(0x52000000),
        borderRadius: BorderRadius.circular(99),
        border: Border.all(color: const Color(0x47FFFFFF)),
      ),
      child: const Padding(
        padding: EdgeInsets.symmetric(horizontal: 9, vertical: 4),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(Icons.lyrics_outlined, size: 11, color: _ink),
            SizedBox(width: 5),
            Text('Melodia are versuri',
                style: TextStyle(
                  color: _ink,
                  fontSize: 10.5,
                  fontWeight: FontWeight.w600,
                )),
          ],
        ),
      ),
    );
  }
}
