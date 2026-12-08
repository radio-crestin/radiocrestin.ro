import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../services/song_lyrics_service.dart';
import '../../types/Station.dart';
import '../../widgets/snapshot_fade_transition.dart';
import '../ambient/tv_activity.dart';
import '../tv_media_keys.dart';
import '../tv_theme.dart';
import '../widgets/tv_blurred_artwork.dart';
import '../widgets/tv_sheet.dart';
import 'tv_player_model.dart';

/// Opens the heard song's lyrics over the whole screen ([TvLyricsPage]).
///
/// The page fades in as an image of itself, never as a live layer.
Future<void> showTvLyrics(BuildContext context, TvPlayerModel model) {
  return Navigator.of(context).push(PageRouteBuilder<void>(
    settings: const RouteSettings(name: '/tv-lyrics'),
    transitionDuration: const Duration(milliseconds: 300),
    reverseTransitionDuration: const Duration(milliseconds: 250),
    pageBuilder: (context, _, __) => TvLyricsPage(model: model),
    transitionsBuilder: (context, animation, _, child) =>
        SnapshotFadeTransition(
      opacity: CurvedAnimation(parent: animation, curve: Curves.easeInOut),
      child: child,
    ),
  ));
}

/// The song's lyrics over the whole player, as Apple TV's `LyricsView`:
/// the song on the left, its words on the right in large lines.
///
/// Synced lyrics follow what the listener hears: the line being sung is
/// bright and stays a third of the way down, the others dimmed. Up and
/// Down take over and move through the lines; four seconds after the last
/// press (or at once with OK) the lines follow the song again. Plain
/// lyrics read verse by verse with Up and Down. "Gata" under the song
/// (Left from the words) and Back close them; another station closes them
/// too. The screen stays on while they show.
class TvLyricsPage extends StatefulWidget {
  const TvLyricsPage({super.key, required this.model});

  final TvPlayerModel model;

  @override
  State<TvLyricsPage> createState() => _TvLyricsPageState();
}

class _TvLyricsPageState extends State<TvLyricsPage> {
  final _store = SongLyricsStore.instance;
  late final Object? _stationId = widget.model.station?.id;

  /// "Gata", under the song: Left from the words reaches it, Right goes
  /// back to them.
  final _done = FocusNode(debugLabel: 'lyrics-done');

  /// Around the words, whichever holds the focus among them.
  final _words =
      FocusNode(debugLabel: 'lyrics-words', canRequestFocus: false);

  @override
  void initState() {
    super.initState();
    widget.model.addListener(_onModel);
    _store.addListener(_onStore);
    _load();
    // Android TV's screensaver would cover words read without a press.
    unawaited(TvScreenOn.keep(true));
  }

  @override
  void dispose() {
    widget.model.removeListener(_onModel);
    _store.removeListener(_onStore);
    _done.dispose();
    _words.dispose();
    unawaited(TvScreenOn.keep(false));
    super.dispose();
  }

  KeyEventResult _wordsKey(FocusNode node, KeyEvent event) {
    if (event.logicalKey != LogicalKeyboardKey.arrowLeft) {
      return KeyEventResult.ignored;
    }
    if (event is KeyDownEvent) _done.requestFocus();
    return KeyEventResult.handled;
  }

  KeyEventResult _doneArrow(TraversalDirection to) {
    if (to == TraversalDirection.right) {
      _words.descendants.where((n) => n.canRequestFocus).lastOrNull
          ?.requestFocus();
    }
    return KeyEventResult.handled;
  }

  void _onModel() {
    // Another station has another song: its lyrics are not these.
    if (widget.model.station?.id != _stationId) {
      Navigator.of(context).maybePop();
      return;
    }
    _load();
    setState(() {});
  }

  void _onStore() => setState(() {});

  /// Loads the shown song's lyrics; tried again here when it failed before.
  void _load() {
    final station = widget.model.station;
    if (station != null && SongLyricsStore.hasLyrics(station)) {
      unawaited(_store.load(station.songId));
    }
  }

  @override
  Widget build(BuildContext context) {
    final station = widget.model.station;
    if (station == null) return const ColoredBox(color: TvColors.background);
    return TvMediaKeys(
      child: Material(
        color: TvColors.background,
        child: Stack(
          fit: StackFit.expand,
          children: [
            TvBlurredArtwork(station: station, dim: 0.72),
            Padding(
              padding: const EdgeInsets.only(left: 60, right: 40),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  // "Gata" out of the song's column, which another song
                  // replaces: the focus stays on it.
                  Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      _SongColumn(station: station),
                      const SizedBox(height: 20),
                      TvDoneButton(
                        focusNode: _done,
                        onArrow: _doneArrow,
                        onPressed: () => Navigator.of(context).maybePop(),
                      ),
                    ],
                  ),
                  const SizedBox(width: 48),
                  Expanded(
                    child: Focus(
                      focusNode: _words,
                      skipTraversal: true,
                      onKeyEvent: _wordsKey,
                      child: _content(station),
                    ),
                  ),
                ],
              ),
            ),
            const _EdgeShades(),
          ],
        ),
      ),
    );
  }

  Widget _content(Station station) {
    final entry = SongLyricsStore.hasLyrics(station)
        ? _store.entryFor(station.songId)
        : null;
    // Another song's words leave the focus on "Gata" when it has it.
    final takesFocus = !_done.hasFocus;
    final (state, child) = switch (entry) {
      LyricsLoaded(:final lyrics) when !lyrics.isEmpty => (
          'loaded',
          _lyricsOf(station, lyrics, takesFocus: takesFocus)
        ),
      LyricsLoading() => (
          'loading',
          _LyricsFocus(
            takesFocus: takesFocus,
            child: const Center(
              child: CircularProgressIndicator(
                  color: TvColors.primary, strokeWidth: 2.5),
            ),
          ),
        ),
      LyricsFailed() => (
          'failed',
          _LyricsMessage(
              'Nu am putut încărca versurile. '
              'Încearcă din nou în câteva momente.',
              takesFocus: takesFocus),
        ),
      _ => (
          'none',
          _LyricsMessage('Melodia aceasta nu are versuri.',
              takesFocus: takesFocus)
        ),
    };
    // Another song's words, or the words after the spinner, fade in as
    // an image of themselves.
    return AnimatedSwitcher(
      duration: TvLook.contentChange,
      transitionBuilder: (child, animation) =>
          SnapshotFadeTransition(opacity: animation, child: child),
      // The words fill their column from its top left, whatever their
      // width.
      layoutBuilder: (current, previous) => Stack(
        fit: StackFit.expand,
        children: [...previous, if (current != null) current],
      ),
      child: KeyedSubtree(
        key: ValueKey('${station.songId}-$state'),
        child: child,
      ),
    );
  }

  Widget _lyricsOf(Station station, SongLyrics lyrics,
      {required bool takesFocus}) {
    final start = LyricsTiming.songStart(lyrics, station);
    if (lyrics.synced.isNotEmpty && start != null) {
      return TvSyncedLyrics(
        lines: lyrics.synced,
        songStart: start,
        rate: LyricsTiming.rate(lyrics, station),
        heardNow: widget.model.heardNow,
        takesFocus: takesFocus,
      );
    }
    return TvPlainLyrics(verses: lyrics.verses, takesFocus: takesFocus);
  }
}

/// The song beside its words: the artwork, the title, the artist and the
/// station.
class _SongColumn extends StatelessWidget {
  const _SongColumn({required this.station});

  final Station station;

  static const _side = 180.0;

  @override
  Widget build(BuildContext context) {
    final String title =
        station.songTitle.isEmpty ? station.title as String : station.songTitle;
    return SizedBox(
      width: _side,
      child: Padding(
        padding: const EdgeInsets.only(top: 90),
        // Another song comes in over the last, as on the player.
        child: AnimatedSwitcher(
          duration: TvLook.contentChange,
          layoutBuilder: (current, previous) => Stack(
            alignment: Alignment.topLeft,
            children: [...previous, if (current != null) current],
          ),
          child: Column(
            key: ValueKey('${station.songId}-$title'),
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Container(
                width: _side,
                height: _side,
                decoration: BoxDecoration(
                  color: TvColors.surfaceVariant,
                  borderRadius: BorderRadius.circular(12),
                  boxShadow: const [
                    BoxShadow(
                        color: Color(0x80000000),
                        blurRadius: 14,
                        offset: Offset(0, 5)),
                  ],
                ),
                clipBehavior: Clip.antiAlias,
                child:
                    station.displayThumbnail(cacheWidth: 360, sourceWidth: 360),
              ),
              const SizedBox(height: 16),
              Text(
                title,
                maxLines: 2,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(
                  color: Colors.white,
                  fontSize: 19,
                  fontWeight: FontWeight.w800,
                ),
              ),
              const SizedBox(height: 2),
              Text(
                station.songArtist,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(
                    color: TvColors.textSecondary, fontSize: 14),
              ),
              const SizedBox(height: 4),
              Text(
                (station.title as String).toUpperCase(),
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(
                  color: TvColors.textTertiary,
                  fontSize: 10,
                  fontWeight: FontWeight.w600,
                  letterSpacing: 0.6,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Holds the focus where there are no words to move through, so the
/// remote's keys stay on this page and Back closes it.
class _LyricsFocus extends StatefulWidget {
  const _LyricsFocus({required this.takesFocus, required this.child});

  final bool takesFocus;
  final Widget child;

  @override
  State<_LyricsFocus> createState() => _LyricsFocusState();
}

class _LyricsFocusState extends State<_LyricsFocus> {
  final _focus = FocusNode(debugLabel: 'lyrics-holder');

  @override
  void initState() {
    super.initState();
    // Over what it replaces, which held the focus until now.
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted && widget.takesFocus) _focus.requestFocus();
    });
  }

  @override
  void dispose() {
    _focus.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) =>
      Focus(focusNode: _focus, child: widget.child);
}

/// A message where the words would be.
class _LyricsMessage extends StatelessWidget {
  const _LyricsMessage(this.text, {required this.takesFocus});

  final String text;
  final bool takesFocus;

  @override
  Widget build(BuildContext context) {
    return _LyricsFocus(
      takesFocus: takesFocus,
      child: Padding(
        padding: const EdgeInsets.only(top: 110),
        child: Text(
          text,
          style: const TextStyle(
            color: TvColors.textSecondary,
            fontSize: 18,
            fontWeight: FontWeight.w600,
          ),
        ),
      ),
    );
  }
}

/// The words fade out at the top and the bottom of the screen: painted
/// shades across the whole page, as a vignette, never a mask layer over
/// the scrolling lines.
class _EdgeShades extends StatelessWidget {
  const _EdgeShades();

  @override
  Widget build(BuildContext context) {
    return const IgnorePointer(
      child: Column(
        children: [
          _Shade(begin: Alignment.topCenter, end: Alignment.bottomCenter),
          Spacer(),
          _Shade(begin: Alignment.bottomCenter, end: Alignment.topCenter),
        ],
      ),
    );
  }
}

class _Shade extends StatelessWidget {
  const _Shade({required this.begin, required this.end});

  final Alignment begin;
  final Alignment end;

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      height: 80,
      width: double.infinity,
      child: DecoratedBox(
        decoration: BoxDecoration(
          gradient: LinearGradient(
            begin: begin,
            end: end,
            colors: const [Color(0xD9000000), Color(0x00000000)],
          ),
        ),
      ),
    );
  }
}

/// Up and Down, held or pressed, as a step through lines or verses.
int? _stepOf(KeyEvent event) {
  if (event is KeyUpEvent) return null;
  return switch (event.logicalKey) {
    LogicalKeyboardKey.arrowUp => -1,
    LogicalKeyboardKey.arrowDown => 1,
    _ => null,
  };
}

// MARK: - Synced

/// Lines lit as they are sung, kept in view as the song goes on.
class TvSyncedLyrics extends StatefulWidget {
  const TvSyncedLyrics({
    super.key,
    required this.lines,
    required this.songStart,
    this.rate = 1,
    required this.heardNow,
    this.takesFocus = true,
  });

  final List<LyricLine> lines;

  /// Takes the focus as it comes in; not when "Gata" holds it.
  final bool takesFocus;

  /// When the song started on the station's timeline.
  final DateTime songStart;

  /// Seconds of the lines' timeline each second ([LyricsTiming.rate]).
  final double rate;

  /// The instant the listener hears now on that timeline: it follows the
  /// buffer and the pauses ([TvPlayerModel.heardNow]).
  final DateTime Function() heardNow;

  @override
  State<TvSyncedLyrics> createState() => _TvSyncedLyricsState();
}

class _TvSyncedLyricsState extends State<TvSyncedLyrics> {
  late final List<GlobalKey> _keys =
      List.generate(widget.lines.length, (_) => GlobalKey());
  final _focus = FocusNode(debugLabel: 'lyrics-lines');
  Timer? _clock;
  Timer? _resume;

  /// The line being sung; null in the introduction.
  int? _current;

  /// The line the listener moved to; null while the lines follow the song.
  int? _browsed;

  /// After the last press, the lines follow the song again.
  static const _browseTimeout = Duration(seconds: 4);

  /// Where the sung line stands: a third of the way down.
  static const _anchor = 0.32;

  @override
  void initState() {
    super.initState();
    _current = _lineNow();
    _clock = Timer.periodic(const Duration(milliseconds: 200), (_) => _tick());
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      if (widget.takesFocus) _focus.requestFocus();
      _show(_current ?? 0, animated: false);
    });
  }

  @override
  void dispose() {
    _clock?.cancel();
    _resume?.cancel();
    _focus.dispose();
    super.dispose();
  }

  int? _lineNow() {
    final elapsed =
        LyricsTiming.elapsed(widget.heardNow(), widget.songStart, widget.rate);
    return LyricsTiming.currentLine(elapsed, widget.lines);
  }

  /// Reads which line is sung five times a second.
  void _tick() {
    final line = _lineNow();
    if (line == _current) return;
    setState(() => _current = line);
    if (_browsed == null) _show(line ?? 0, animated: true);
  }

  void _show(int line, {required bool animated}) {
    final target = _keys[line.clamp(0, _keys.length - 1)].currentContext;
    if (target == null) return;
    Scrollable.ensureVisible(
      target,
      alignment: _anchor,
      duration: animated ? const Duration(milliseconds: 450) : Duration.zero,
      curve: Curves.easeOutCubic,
    );
  }

  KeyEventResult _onKey(FocusNode node, KeyEvent event) {
    final step = _stepOf(event);
    if (step != null) {
      _browse(step);
      return KeyEventResult.handled;
    }
    final isSelect = event.logicalKey == LogicalKeyboardKey.select ||
        event.logicalKey == LogicalKeyboardKey.enter;
    if (isSelect && _browsed != null) {
      if (event is KeyDownEvent) _follow();
      return KeyEventResult.handled;
    }
    return KeyEventResult.ignored;
  }

  /// The listener takes over: the line moved to takes the sung line's
  /// place on the screen.
  void _browse(int step) {
    final from = _browsed ?? _current ?? 0;
    final to = (from + step).clamp(0, widget.lines.length - 1);
    setState(() => _browsed = to);
    _show(to, animated: true);
    _resume?.cancel();
    _resume = Timer(_browseTimeout, _follow);
  }

  void _follow() {
    _resume?.cancel();
    if (!mounted) return;
    setState(() => _browsed = null);
    _show(_current ?? 0, animated: true);
  }

  _Emphasis _emphasisOf(int index) {
    final browsed = _browsed;
    if (browsed != null) {
      if (index == browsed) return _Emphasis.lit;
      return index == _current ? _Emphasis.sung : _Emphasis.dim;
    }
    return index == _current ? _Emphasis.lit : _Emphasis.dim;
  }

  @override
  Widget build(BuildContext context) {
    return Focus(
      focusNode: _focus,
      onKeyEvent: _onKey,
      child: LayoutBuilder(
        builder: (context, box) => SingleChildScrollView(
          physics: const NeverScrollableScrollPhysics(),
          // The first line stands at the anchor before any scroll,
          // and the last one can reach it.
          padding: EdgeInsets.only(
            top: box.maxHeight * _anchor,
            bottom: box.maxHeight * (1 - _anchor),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              for (final (i, line) in widget.lines.indexed)
                _LyricLineRow(
                  key: _keys[i],
                  text: line.text,
                  emphasis: _emphasisOf(i),
                ),
            ],
          ),
        ),
      ),
    );
  }
}

enum _Emphasis {
  /// The line in focus: sung, or moved to.
  lit(1),

  /// The line being sung while the listener looks at another.
  sung(0.7),
  dim(0.3);

  const _Emphasis(this.alpha);

  final double alpha;
}

/// One synced line; a pause in the singing shows as a note. Its emphasis
/// changes its colour and size, never an opacity layer.
class _LyricLineRow extends StatelessWidget {
  const _LyricLineRow({super.key, required this.text, required this.emphasis});

  final String text;
  final _Emphasis emphasis;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 8),
      child: AnimatedScale(
        scale: emphasis == _Emphasis.dim ? 0.96 : 1,
        alignment: Alignment.centerLeft,
        duration: TvLook.contentChange,
        curve: Curves.easeInOut,
        child: AnimatedDefaultTextStyle(
          duration: TvLook.contentChange,
          curve: Curves.easeInOut,
          style: TextStyle(
            color: Colors.white.withValues(alpha: emphasis.alpha),
            fontSize: 28,
            fontWeight: FontWeight.w700,
            height: 1.25,
          ),
          child: Text(text.isEmpty ? '♪' : text, maxLines: 3),
        ),
      ),
    );
  }
}

// MARK: - Plain

/// The words verse by verse; Up and Down move from verse to verse and the
/// page follows.
class TvPlainLyrics extends StatefulWidget {
  const TvPlainLyrics({
    super.key,
    required this.verses,
    this.takesFocus = true,
  });

  final List<String> verses;

  /// Takes the focus as it comes in; not when "Gata" holds it.
  final bool takesFocus;

  @override
  State<TvPlainLyrics> createState() => _TvPlainLyricsState();
}

class _TvPlainLyricsState extends State<TvPlainLyrics> {
  late final List<GlobalKey> _keys =
      List.generate(widget.verses.length, (_) => GlobalKey());
  final _focus = FocusNode(debugLabel: 'lyrics-verses');
  int _verse = 0;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted && widget.takesFocus) _focus.requestFocus();
    });
  }

  @override
  void dispose() {
    _focus.dispose();
    super.dispose();
  }

  KeyEventResult _onKey(FocusNode node, KeyEvent event) {
    final step = _stepOf(event);
    if (step == null) return KeyEventResult.ignored;
    final to = (_verse + step).clamp(0, widget.verses.length - 1);
    if (to != _verse) {
      setState(() => _verse = to);
      final target = _keys[to].currentContext;
      if (target != null) {
        Scrollable.ensureVisible(
          target,
          alignment: 0.3,
          duration: const Duration(milliseconds: 350),
          curve: Curves.easeOutCubic,
        );
      }
    }
    return KeyEventResult.handled;
  }

  @override
  Widget build(BuildContext context) {
    return Focus(
      focusNode: _focus,
      onKeyEvent: _onKey,
      child: LayoutBuilder(
        builder: (context, box) => SingleChildScrollView(
          physics: const NeverScrollableScrollPhysics(),
          padding: EdgeInsets.only(top: 90, bottom: box.maxHeight * 0.7),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              for (final (i, verse) in widget.verses.indexed)
                Padding(
                  key: _keys[i],
                  padding: const EdgeInsets.only(bottom: 24),
                  child: AnimatedDefaultTextStyle(
                    duration: TvLook.contentChange,
                    curve: Curves.easeInOut,
                    style: TextStyle(
                      color: Colors.white
                          .withValues(alpha: i == _verse ? 1 : 0.45),
                      fontSize: 21,
                      fontWeight: FontWeight.w600,
                      height: 1.45,
                    ),
                    child: Text(verse),
                  ),
                ),
            ],
          ),
        ),
      ),
    );
  }
}
