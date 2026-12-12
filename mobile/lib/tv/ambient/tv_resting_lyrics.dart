import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../../services/song_lyrics_service.dart';
import '../../widgets/snapshot_fade_transition.dart';
import 'tv_ambient_settings.dart';
import 'tv_resting_screens.dart';

/// Which synced lines the resting screen shows, as Apple TV's
/// `LyricsWindow`: the one being sung, large, and the next one, faint,
/// rising into its place when its time comes.
abstract final class TvLyricsWindow {
  /// Lines shown under the sung one.
  static const after = 1;

  /// The first line shown and the one after the last, while [current] is
  /// sung. In the introduction (null) the first one, waiting; past the
  /// last line, the last one.
  static (int, int) lines(int? current, int count) {
    if (count <= 0) return (0, 0);
    if (current == null) return (0, 1);
    final sung = current.clamp(0, count - 1);
    return (sung, math.min(count, sung + after + 1));
  }

  /// How far [index] stands from the sung line: 0 for it, 1 for the next.
  /// In the introduction the first line is the next one.
  static int distance(int index, int? current) => index - (current ?? -1);

  /// How bright a line is: the sung one fully, the next one faintly.
  static double alpha(int distance) => switch (distance) {
        0 => 1,
        1 => 0.32,
        _ => 0,
      };
}

/// How a lyrics line is laid out on the resting screen, as Apple TV's
/// `LyricLineFit`: once, at a size that keeps it on one line in the
/// lyrics' room, sung or not. Being sung only scales and brightens it, so
/// it never wraps differently as it comes.
abstract final class TvLyricLineFit {
  /// The sung line's size: readable across the room.
  static const sungSize = 32.0;

  /// A long line is set smaller to stay on one line, down to this; past
  /// it, it takes two.
  static const minimumSize = 22.0;

  /// The next line, drawn at the sung line's layout, scaled down.
  static const hintScale = 0.6;

  static const lineHeight = 1.2;

  static TextStyle style(double size) => TextStyle(
        fontSize: size,
        fontWeight: FontWeight.w700,
        height: lineHeight,
      );

  /// The size [text] is laid out at in [room]: the sung size when it fits
  /// on one line, else as much smaller as it needs, not under the minimum.
  static double fontSize(String text, double room) {
    final width = _measure(text, sungSize, double.infinity).width;
    final usable = room * 0.98;
    if (room <= 0 || width <= usable) return sungSize;
    return math.max(minimumSize, (sungSize * usable / width).floorToDouble());
  }

  /// The height [text] takes at [size] in [room], on one line or two.
  static double height(String text, double size, double room) =>
      _measure(text, size, room).height;

  static Size _measure(String text, double size, double room) {
    final painter = TextPainter(
      text: TextSpan(text: text, style: style(size)),
      maxLines: 2,
      textDirection: TextDirection.ltr,
    )..layout(maxWidth: room);
    final measured = painter.size;
    painter.dispose();
    return measured;
  }
}

/// Lyrics without times on the resting screen, as Apple TV's
/// `PlainLyricsPages`: a page of a line or two at a time, never across
/// verses, all as bright, the next page every [interval].
abstract final class TvPlainLyricsPages {
  static const linesPerPage = 2;

  /// Long enough to read two lines from the sofa.
  static const interval = Duration(seconds: 7);

  static List<List<String>> pages(List<String> verses) => [
        for (final verse in verses)
          ..._chunks(verse
              .split('\n')
              .map((line) => line.trim())
              .where((line) => line.isNotEmpty)
              .toList()),
      ];

  static Iterable<List<String>> _chunks(List<String> lines) sync* {
    for (var i = 0; i < lines.length; i += linesPerPage) {
      yield lines.sublist(i, math.min(lines.length, i + linesPerPage));
    }
  }

  /// The page shown [elapsed] into the song (or into the rest).
  static int pageAt(Duration elapsed, int count) {
    if (count <= 0 || elapsed.isNegative) return 0;
    return (elapsed.inMilliseconds ~/ interval.inMilliseconds) % count;
  }
}

/// The heard song's lyrics on the resting screen, above what plays, as
/// Apple TV's `AmbientLyrics`, while "Versuri pe ecranul de redare" is on.
///
/// Synced lyrics show the line being sung, large and bright, and the next
/// one faint under it ([TvLyricsWindow]); when its time comes, the sung
/// line glides up and fades while the next one rises into its place,
/// growing and brightening, in one slow ease. Each line is laid out once,
/// at its fitted size ([TvLyricLineFit]): being sung only scales it, so it
/// never wraps anew. Lyrics without times show a line or two at a time,
/// all as bright ([TvPlainLyricsPages]): nothing pretends to follow the
/// singing. They come in once loaded, from the app's one store
/// ([SongLyricsStore], one fetch a song), and fade out and in with the
/// song, as an image of themselves. Nothing for a song without lyrics;
/// its place stays, empty.
class TvRestingLyrics extends StatefulWidget {
  const TvRestingLyrics({
    super.key,
    required this.playing,
    required this.appear,
  });

  final TvRestingNowPlaying playing;

  /// The resting screen coming in.
  final Animation<double> appear;

  /// The sung line (on two lines at most) and the next one, faint.
  static const height = 130.0;

  /// Above what plays.
  static const gap = 28.0;

  /// The lines' room: wide, clear of the right edge.
  static const width = 800.0;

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
  /// the song's start is known, else its verses a page at a time.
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
    final pages = TvPlainLyricsPages.pages(lyrics.verses);
    return pages.isEmpty ? null : _PageWords(pages);
  }

  @override
  Widget build(BuildContext context) {
    final words = _words;
    final heardNow = widget.playing.heardNow ?? DateTime.now;
    final Widget content = switch (words) {
      _SyncedWords(:final lines, :final songStart) => _SyncedLyrics(
          lines: lines, songStart: songStart, heardNow: heardNow),
      _PageWords(:final pages) => _LyricsPages(
          pages: pages,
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
              child: SizedBox(
                width: TvRestingLyrics.width,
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
                        clipBehavior: Clip.none,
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

class _PageWords extends _Words {
  const _PageWords(this.pages);

  final List<List<String>> pages;

  @override
  String get kind => 'pages';
}

/// From one line, or one page, to the next: slow and soft (the user: "the
/// animation to the next verse must be much more ease").
const _move = Duration(milliseconds: 800);
const _moveCurve = Curves.easeInOutCubic;

// MARK: - Synced

/// The sung line and the next one. Each line slides from its place to the
/// next and grows as it comes; the sung line leaving glides up out of
/// sight and the one after the next rises in from below, both painted
/// with an alpha, never an opacity layer.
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

  static const spacing = 9.0;

  /// How far the line leaving glides up, and the one coming rises.
  static const drift = 28.0;

  @override
  State<_SyncedLyrics> createState() => _SyncedLyricsState();
}

class _SyncedLyricsState extends State<_SyncedLyrics> {
  Timer? _clock;

  /// The line being sung; null in the introduction.
  int? _current;

  /// Each line's fitted size, measured once.
  final Map<int, double> _sizes = {};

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

  String _text(int index) {
    final text = widget.lines[index].text;
    return text.isEmpty ? '♪' : text;
  }

  double _size(int index) => _sizes[index] ??=
      TvLyricLineFit.fontSize(_text(index), TvRestingLyrics.width);

  double _height(int index) =>
      TvLyricLineFit.height(_text(index), _size(index), TvRestingLyrics.width);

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
            width: TvRestingLyrics.width,
            top: line.top,
            height: _height(line.index),
            child: AnimatedScale(
              scale: line.isSung ? 1 : TvLyricLineFit.hintScale,
              alignment: Alignment.topLeft,
              duration: _move,
              curve: _moveCurve,
              child: TvRestingLyricLine(
                text: _text(line.index),
                isSung: line.isSung,
                alpha: line.alpha,
                fontSize: _size(line.index),
              ),
            ),
          ),
      ],
    );
  }

  /// Where each line stands: the sung one at the top, the next under it;
  /// and one line more on each side, unseen, so the sung one leaving
  /// glides up out of sight and the one coming rises in from below.
  List<({int index, double top, bool isSung, double alpha})> _placed() {
    final count = widget.lines.length;
    final (first, end) = TvLyricsWindow.lines(_current, count);
    final placed = <({int index, double top, bool isSung, double alpha})>[
      if (first > 0)
        (
          index: first - 1,
          top: -_SyncedLyrics.drift * 2,
          // It leaves as it was sung, at its full size.
          isSung: true,
          alpha: 0,
        ),
    ];
    var top = 0.0;
    for (var i = first; i < math.min(count, end + 1); i++) {
      final isSung = i == _current;
      final shown = i < end;
      final alpha =
          shown ? TvLyricsWindow.alpha(TvLyricsWindow.distance(i, _current)) : 0.0;
      placed.add((
        index: i,
        top: shown ? top : top + _SyncedLyrics.drift,
        isSung: isSung,
        alpha: alpha,
      ));
      top += _height(i) + _SyncedLyrics.spacing;
    }
    return placed;
  }
}

/// One line of the resting screen's lyrics, at its fitted size; a pause in
/// the singing shows as a note. Its brightness moves with the song,
/// painted, never an opacity layer.
class TvRestingLyricLine extends StatelessWidget {
  const TvRestingLyricLine({
    super.key,
    required this.text,
    required this.isSung,
    required this.alpha,
    this.fontSize = TvLyricLineFit.sungSize,
  });

  final String text;

  /// The line being sung, at its full size; the next one is scaled down.
  final bool isSung;
  final double alpha;

  /// The size it is laid out at, sung or not ([TvLyricLineFit]).
  final double fontSize;

  @override
  Widget build(BuildContext context) {
    return AnimatedDefaultTextStyle(
      duration: _move,
      curve: _moveCurve,
      style: TvLyricLineFit.style(fontSize).copyWith(
        color: Colors.white.withValues(alpha: alpha),
        shadows: [
          Shadow(
              color: Colors.black.withValues(alpha: 0.55 * alpha),
              blurRadius: 10),
        ],
      ),
      child: Text(text, maxLines: 2),
    );
  }
}

// MARK: - Pages

/// Lyrics without times: a page of a line or two, all as bright, the next
/// page rising in as this one glides up every
/// [TvPlainLyricsPages.interval]. They follow the song's time when it is
/// known, else the rest's.
class _LyricsPages extends StatefulWidget {
  const _LyricsPages({
    required this.pages,
    required this.songStart,
    required this.heardNow,
  });

  final List<List<String>> pages;
  final DateTime? songStart;
  final DateTime Function() heardNow;

  @override
  State<_LyricsPages> createState() => _LyricsPagesState();
}

class _LyricsPagesState extends State<_LyricsPages> {
  final _shownSince = DateTime.now();
  Timer? _clock;
  int _page = 0;

  @override
  void initState() {
    super.initState();
    _page = _pageNow();
    _clock = Timer.periodic(const Duration(seconds: 1), (_) {
      final page = _pageNow();
      if (page != _page) setState(() => _page = page);
    });
  }

  @override
  void dispose() {
    _clock?.cancel();
    super.dispose();
  }

  int _pageNow() {
    final start = widget.songStart;
    final elapsed = start == null
        ? DateTime.now().difference(_shownSince)
        : widget.heardNow().difference(start);
    return TvPlainLyricsPages.pageAt(elapsed, widget.pages.length);
  }

  @override
  Widget build(BuildContext context) {
    final key = ValueKey(_page);
    return AnimatedSwitcher(
      duration: _move,
      switchInCurve: _moveCurve,
      switchOutCurve: _moveCurve,
      // The page coming rises from below; the one going glides up.
      transitionBuilder: (child, animation) => SlideTransition(
        position: Tween(
          begin: child.key == key ? const Offset(0, 0.25) : const Offset(0, -0.4),
          end: Offset.zero,
        ).animate(animation),
        child: SnapshotFadeTransition(opacity: animation, child: child),
      ),
      layoutBuilder: (current, previous) => Stack(
        clipBehavior: Clip.none,
        alignment: Alignment.topLeft,
        children: [...previous, if (current != null) current],
      ),
      child: Column(
        key: key,
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          for (final line in widget.pages[_page])
            Padding(
              padding: const EdgeInsets.only(bottom: _SyncedLyrics.spacing),
              child: TvRestingLyricLine(
                text: line,
                isSung: true,
                alpha: 1,
                fontSize: TvLyricLineFit.fontSize(line, TvRestingLyrics.width),
              ),
            ),
        ],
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
