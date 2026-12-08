import 'dart:async';
import 'dart:math' as math;
import 'dart:ui' show lerpDouble;

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';

import '../../services/song_lyrics_service.dart';
import '../../widgets/snapshot_fade_transition.dart';
import 'tv_ambient_settings.dart';
import 'tv_resting_screens.dart';

/// When the resting screen moves on to a line, as Apple TV's `LyricsLead`:
/// a little before it is sung, so it can be read first (the user:
/// "display things a bit faster, even before saying that verse for a few
/// seconds so that the brain can read it and be prepared to sing it").
///
/// Line `i` comes [lead] before its time, but never before the line before
/// it is half sung: at `max(time(i) - lead, midpoint of line i - 1)`. It is
/// never later than its own time. The first line comes [lead] early; the
/// last one stays to the end.
abstract final class TvLyricsLead {
  static const lead = Duration(seconds: 2);

  /// When line [index] becomes the sung line, from the start of the song.
  static Duration comesAt(int index, List<LyricLine> lines) {
    final at = lines[index].at;
    if (index == 0) return at - lead;
    final midpointBefore = (lines[index - 1].at + at) ~/ 2;
    final early = at - lead;
    return early > midpointBefore ? early : midpointBefore;
  }

  /// The line shown as sung [elapsed] into the song (the heard time);
  /// null before the first one comes.
  static int? shownLine(Duration elapsed, List<LyricLine> lines) {
    for (var i = lines.length - 1; i >= 0; i--) {
      if (comesAt(i, lines) <= elapsed) return i;
    }
    return null;
  }
}

/// Which synced lines the resting screen shows, as Apple TV's
/// `LyricsWindow`: the one sung, bright, between the one before it and the
/// one after it, dimmed. Before the first line, the first two wait,
/// dimmed, the first where the sung one stands.
abstract final class TvLyricsWindow {
  static const dim = 0.5;

  /// The line standing in the middle: the sung one, else the first.
  static int middle(int? current, int count) =>
      count <= 0 ? 0 : (current ?? 0).clamp(0, count - 1);

  /// The first line in sight and the one after the last.
  static (int, int) lines(int? current, int count) {
    if (count <= 0) return (0, 0);
    if (current == null) return (0, math.min(count, 2));
    final sung = middle(current, count);
    return (math.max(0, sung - 1), math.min(count, sung + 2));
  }

  /// The lines in sight and how bright each is.
  static Map<int, double> alphas(int? current, int count) {
    final (first, end) = lines(current, count);
    final sung = current == null ? null : middle(current, count);
    return {for (var i = first; i < end; i++) i: i == sung ? 1.0 : dim};
  }
}

/// The size of the resting screen's lyrics, as Apple TV's `LyricLineFit`:
/// one for every line of a song, sung or not (the user: "have the same
/// font size and just the colors to be a bit different for the active
/// verse"), the largest at which all its lines stay on one line.
abstract final class TvLyricLineFit {
  /// Readable across the room.
  static const size = 30.0;

  /// A song with a long line is set smaller, down to this; past it, that
  /// line takes two.
  static const minimumSize = 22.0;

  static const _lineHeight = 1.2;

  static TextStyle style(double size) => TextStyle(
        fontSize: size,
        fontWeight: FontWeight.w700,
        height: _lineHeight,
      );

  static double lineHeight(double size) => size * _lineHeight;

  /// The size [text] alone needs to stay on one line in [room].
  static double fontSize(String text, double room) {
    final width = _measure(text, size, double.infinity).width;
    final usable = room * 0.98;
    if (room <= 0 || width <= usable) return size;
    return math.max(minimumSize, (size * usable / width).floorToDouble());
  }

  /// One size for all of a song's lines: the one its longest line needs.
  static double songSize(List<String> texts, double room) => texts.fold(
      size, (smallest, text) => math.min(smallest, fontSize(text, room)));

  /// How many lines [text] takes at [size] in [room], two at most.
  static int lineCount(String text, double size, double room) =>
      (_measure(text, size, room).height / lineHeight(size)).round().clamp(1, 2);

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

/// A song's lines as one column, all at one size, seen through a window
/// three lines tall that fades at its edges, as Apple TV's
/// `LyricsColumn`. It scrolls (the user: "like a scrolling, not a scalling
/// thing"): a line moving on moves it up by exactly that line's height.
class TvLyricsColumn {
  factory TvLyricsColumn(List<String> texts, double room) {
    final size = TvLyricLineFit.songSize(texts, room);
    return TvLyricsColumn._(size, [
      for (final text in texts)
        TvLyricLineFit.lineCount(text, size, room) *
            TvLyricLineFit.lineHeight(size),
    ]);
  }

  const TvLyricsColumn._(this.size, this.rowHeights);

  final double size;

  /// Each line's height: one line, or two for a line too long even at the
  /// smallest size.
  final List<double> rowHeights;

  static double spacingFor(double size) => (size * 0.25).roundToDouble();

  /// The faded band at the top and the bottom, where lines come and go.
  static double edgeFor(double size) =>
      (TvLyricLineFit.lineHeight(size) * 0.6).roundToDouble();

  /// The window's height: three lines and their edges.
  static double heightFor(double size) =>
      3 * TvLyricLineFit.lineHeight(size) +
      2 * spacingFor(size) +
      2 * edgeFor(size);

  double get spacing => spacingFor(size);
  double get edge => edgeFor(size);
  double get height => heightFor(size);
  double get _pitch => TvLyricLineFit.lineHeight(size) + spacing;

  /// Where the sung line's top stands in the window: the middle line.
  double get middleSlot => edge + _pitch;

  /// Where a page of plain lyrics starts: two lines in the middle.
  double get pageSlot => edge + _pitch / 2;

  /// The top of line [index] in the column.
  double top(int index) {
    var top = 0.0;
    for (var i = 0; i < index && i < rowHeights.length; i++) {
      top += rowHeights[i] + spacing;
    }
    return top;
  }

  /// How far down the column is drawn so line [index] stands at [slot].
  double offset(int index, double slot) => slot - top(index);

  /// How much of a line at [top], [rowHeight] tall, the faded edges let
  /// through: all of it inside, none past them.
  double edgeAlpha(double top, double rowHeight) {
    final center = top + rowHeight / 2;
    final inside = math.min(center, height - center) / edge;
    return inside.clamp(0.0, 1.0);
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

  /// How many times the pages went round by then: from the last page the
  /// first comes back with a fade, not a scroll all the way back.
  static int roundAt(Duration elapsed, int count) {
    if (count <= 0 || elapsed.isNegative) return 0;
    return (elapsed.inMilliseconds ~/ interval.inMilliseconds) ~/ count;
  }

  /// The first line of each page in the pages' lines, one after another.
  static List<int> firstLines(List<List<String>> pages) {
    final starts = <int>[];
    var start = 0;
    for (final page in pages) {
      starts.add(start);
      start += page.length;
    }
    return starts;
  }
}

/// The heard song's lyrics on the resting screen, above what plays, as
/// Apple TV's `AmbientLyrics`, while "Versuri pe ecranul de redare" is on.
///
/// Synced lyrics show three lines of one column, all at one size: the one
/// sung, white, between the one before it and the one after it, dimmed
/// ([TvLyricsWindow]). A line comes a little before it is sung
/// ([TvLyricsLead]); the column then scrolls up by that line's height in
/// one soft ease while the new line brightens and the old one dims, and
/// lines come and go through the window's faded edges. Lyrics without
/// times show two lines at a time, all as bright, scrolling up by a page
/// every few seconds ([TvPlainLyricsPages]). They come in once loaded,
/// from the app's one store ([SongLyricsStore], one fetch a song), and
/// fade out and in with the song, as an image of themselves. Nothing for
/// a song without lyrics; its place stays, empty.
class TvRestingLyrics extends StatefulWidget {
  const TvRestingLyrics({
    super.key,
    required this.playing,
    required this.appear,
  });

  final TvRestingNowPlaying playing;

  /// The resting screen coming in.
  final Animation<double> appear;

  /// Three lines at the largest size, and the window's faded edges.
  static final height = TvLyricsColumn.heightFor(TvLyricLineFit.size);

  /// Above what plays, under the window's faded edge.
  static const gap = 10.0;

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
      null => const SizedBox.shrink(),
    };
    return Padding(
      padding: const EdgeInsets.only(bottom: TvRestingLyrics.gap),
      child: SizedBox(
        height: TvRestingLyrics.height,
        child: Stack(
          clipBehavior: Clip.none,
          children: [
            _LyricsShade(appear: widget.appear, isShown: words != null),
            // A smaller song's window stands at the bottom, by the song.
            Align(
              alignment: Alignment.bottomLeft,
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
                        alignment: Alignment.bottomLeft,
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

/// From one line, or one page, to the next: a slow, soft scroll, as Apple
/// TV's (`easeInOut`, 0.75 s).
const _move = Duration(milliseconds: 750);
const _moveCurve = Curves.easeInOut;

// MARK: - Synced

/// The sung line between the one before and the one after, scrolling on
/// as the song is heard.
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

  @override
  State<_SyncedLyrics> createState() => _SyncedLyricsState();
}

class _SyncedLyricsState extends State<_SyncedLyrics> {
  late final _texts = [
    for (final line in widget.lines) line.text.isEmpty ? '♪' : line.text,
  ];
  late final _column = TvLyricsColumn(_texts, TvRestingLyrics.width);
  Timer? _clock;

  /// The line shown as sung; null before the first one comes.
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

  int? _lineNow() => TvLyricsLead.shownLine(
      widget.heardNow().difference(widget.songStart), widget.lines);

  /// Reads which line is shown five times a second.
  void _tick() {
    final line = _lineNow();
    if (line != _current) setState(() => _current = line);
  }

  @override
  Widget build(BuildContext context) {
    final count = widget.lines.length;
    return _LyricsScroll(
      texts: _texts,
      column: _column,
      shown: TvLyricsWindow.middle(_current, count),
      slot: _column.middleSlot,
      alphas: TvLyricsWindow.alphas(_current, count),
      sung: _current,
    );
  }
}

// MARK: - Pages

/// Lyrics without times: a page of a line or two, all as bright, the
/// column scrolling up by a page every [TvPlainLyricsPages.interval]. They
/// follow the song's time when it is known, else the rest's. After the
/// last page the first fades back in.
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
  late final _texts = [for (final page in widget.pages) ...page];
  late final _firstLines = TvPlainLyricsPages.firstLines(widget.pages);
  late final _column = TvLyricsColumn(_texts, TvRestingLyrics.width);
  Timer? _clock;
  int _page = 0;
  int _round = 0;

  @override
  void initState() {
    super.initState();
    _read();
    _clock = Timer.periodic(const Duration(seconds: 1), (_) {
      final page = _page, round = _round;
      _read();
      if (page != _page || round != _round) setState(() {});
    });
  }

  @override
  void dispose() {
    _clock?.cancel();
    super.dispose();
  }

  void _read() {
    final start = widget.songStart;
    final elapsed = start == null
        ? DateTime.now().difference(_shownSince)
        : widget.heardNow().difference(start);
    final count = widget.pages.length;
    _page = TvPlainLyricsPages.pageAt(elapsed, count);
    _round = TvPlainLyricsPages.roundAt(elapsed, count);
  }

  @override
  Widget build(BuildContext context) {
    final first = _firstLines[_page];
    return AnimatedSwitcher(
      duration: _move,
      switchInCurve: _moveCurve,
      switchOutCurve: _moveCurve,
      transitionBuilder: (child, animation) =>
          SnapshotFadeTransition(opacity: animation, child: child),
      layoutBuilder: (current, previous) => Stack(
        clipBehavior: Clip.none,
        alignment: Alignment.bottomLeft,
        children: [...previous, if (current != null) current],
      ),
      child: _LyricsScroll(
        key: ValueKey(_round),
        texts: _texts,
        column: _column,
        shown: first,
        slot: _column.pageSlot,
        alphas: {
          for (var i = first; i < first + widget.pages[_page].length; i++)
            i: 1.0,
        },
      ),
    );
  }
}

// MARK: - The column

/// A window on a column of lyrics lines, all at the column's size. Line
/// [shown] stands at [slot]; when it changes, the column scrolls there in
/// one soft ease while each line's brightness moves from what it was to
/// [alphas] (absent: out of sight) in the same move. The window's top and
/// bottom fade the lines coming and going. Each line is painted with its
/// alpha, never through an opacity layer.
class _LyricsScroll extends StatefulWidget {
  const _LyricsScroll({
    super.key,
    required this.texts,
    required this.column,
    required this.shown,
    required this.slot,
    required this.alphas,
    this.sung,
  });

  final List<String> texts;
  final TvLyricsColumn column;
  final int shown;
  final double slot;
  final Map<int, double> alphas;

  /// The line being sung, for the tests; null for plain lyrics.
  final int? sung;

  @override
  State<_LyricsScroll> createState() => _LyricsScrollState();
}

class _LyricsScrollState extends State<_LyricsScroll>
    with SingleTickerProviderStateMixin {
  late final _scroll = AnimationController(vsync: this, duration: _move)
    ..value = 1;
  late double _fromOffset = _target, _toOffset = _target;
  late Map<int, double> _from = widget.alphas, _to = widget.alphas;

  double get _target => widget.column.offset(widget.shown, widget.slot);

  @override
  void didUpdateWidget(_LyricsScroll old) {
    super.didUpdateWidget(old);
    if (old.shown == widget.shown && mapEquals(old.alphas, widget.alphas)) {
      return;
    }
    // From wherever the last move had got to.
    final t = _moveCurve.transform(_scroll.value);
    _fromOffset = lerpDouble(_fromOffset, _toOffset, t)!;
    _from = {
      for (final i in {..._from.keys, ..._to.keys})
        i: lerpDouble(_from[i] ?? 0, _to[i] ?? 0, t)!,
    };
    _toOffset = _target;
    _to = widget.alphas;
    _scroll.forward(from: 0);
  }

  @override
  void dispose() {
    _scroll.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final column = widget.column;
    return SizedBox(
      width: TvRestingLyrics.width,
      height: column.height,
      child: AnimatedBuilder(
        animation: _scroll,
        builder: (context, _) {
          final t = _moveCurve.transform(_scroll.value);
          final offset = lerpDouble(_fromOffset, _toOffset, t)!;
          return Stack(
            clipBehavior: Clip.none,
            children: [
              for (final i in {..._from.keys, ..._to.keys})
                if (_line(i, offset, t) case final line?) line,
            ],
          );
        },
      ),
    );
  }

  Widget? _line(int index, double offset, double t) {
    final column = widget.column;
    final top = column.top(index) + offset;
    final height = column.rowHeights[index];
    final alpha = lerpDouble(_from[index] ?? 0, _to[index] ?? 0, t)! *
        column.edgeAlpha(top, height);
    if (alpha <= 0.004) return null;
    return Positioned(
      key: ValueKey(index),
      left: 0,
      top: top,
      width: TvRestingLyrics.width,
      height: height,
      child: TvRestingLyricLine(
        text: widget.texts[index],
        isSung: index == widget.sung,
        alpha: alpha,
        fontSize: column.size,
      ),
    );
  }
}

/// One line of the resting screen's lyrics, at its song's size; a pause in
/// the singing shows as a note. Its brightness moves with the scroll,
/// painted, never an opacity layer.
class TvRestingLyricLine extends StatelessWidget {
  const TvRestingLyricLine({
    super.key,
    required this.text,
    required this.isSung,
    required this.alpha,
    this.fontSize = TvLyricLineFit.size,
  });

  final String text;

  /// The line being sung: white, where the others are dimmed.
  final bool isSung;
  final double alpha;

  /// The song's size ([TvLyricLineFit.songSize]), sung or not.
  final double fontSize;

  @override
  Widget build(BuildContext context) {
    return Text(
      text,
      maxLines: 2,
      style: TvLyricLineFit.style(fontSize).copyWith(
        color: Colors.white.withValues(alpha: alpha),
        shadows: [
          Shadow(
              color: Colors.black.withValues(alpha: 0.55 * alpha),
              blurRadius: 10),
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
/// "Versuri pe ecranul de redare" is off: the lyrics button on the
/// station's page, or Settings, shows the words.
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
