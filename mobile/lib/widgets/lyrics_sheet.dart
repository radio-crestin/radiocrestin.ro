import 'dart:async';

import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';

import '../appAudioHandler.dart';
import '../services/song_lyrics_service.dart';
import '../services/station_data_service.dart';
import '../theme.dart';
import '../types/Station.dart';
import 'snapshot_fade_transition.dart';

/// The "Versuri" chip over the full player's artwork, shown while the song
/// heard has lyrics: it opens them ([LyricsSheet]).
///
/// The chip itself is small, so the touches around it count too: its tap
/// target is at least 48 tall, whatever the text size.
class LyricsChip extends StatelessWidget {
  const LyricsChip({super.key, required this.onPressed});

  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      button: true,
      label: 'Versuri',
      excludeSemantics: true,
      onTap: onPressed,
      child: GestureDetector(
        behavior: HitTestBehavior.opaque,
        onTap: onPressed,
        child: ConstrainedBox(
          constraints: const BoxConstraints(
            minWidth: kMinInteractiveDimension,
            minHeight: kMinInteractiveDimension,
          ),
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 8),
            child: Center(
              widthFactor: 1,
              heightFactor: 1,
              child: MediaQuery.withClampedTextScaling(
                maxScaleFactor: 1.35,
                child: _ChipFace(onPressed: onPressed),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// The chip's dark pill: a lyrics icon and "Versuri", readable over any
/// artwork.
class _ChipFace extends StatelessWidget {
  const _ChipFace({required this.onPressed});

  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) {
    return Material(
      color: Colors.black.withValues(alpha: 0.6),
      shape: const StadiumBorder(),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: onPressed,
        child: const Padding(
          padding: EdgeInsets.fromLTRB(10, 7, 12, 7),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(Icons.lyrics_outlined, size: 16, color: Colors.white),
              SizedBox(width: 6),
              Text(
                'Versuri',
                style: TextStyle(
                  color: Colors.white,
                  fontSize: 13,
                  fontWeight: FontWeight.w700,
                  height: 1.0,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// The heard song's lyrics in a tall sheet over the player, as Apple
/// Music's and Spotify's: the song on top, its words under it.
///
/// Synced lyrics follow what the listener hears (the buffer setting and
/// the pauses included): the line being sung is bright and stays a third of
/// the way down, the others dimmed. A drag moves through them freely; four
/// seconds after it, the lines follow the song again. Plain lyrics scroll
/// as text, and can be selected and copied.
///
/// Another song on the station shows its own lyrics, or says it has none;
/// another station closes the sheet.
class LyricsSheet extends StatefulWidget {
  const LyricsSheet({super.key, required this.audioHandler});

  final AppAudioHandler audioHandler;

  /// Opens the sheet above the whole app, mini player included.
  static Future<void> show(
    BuildContext context, {
    required AppAudioHandler audioHandler,
  }) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    return showModalBottomSheet<void>(
      context: context,
      useRootNavigator: true,
      isScrollControlled: true,
      useSafeArea: true,
      backgroundColor: Colors.transparent,
      elevation: 0,
      barrierColor: Colors.black.withValues(alpha: isDark ? 0.4 : 0.32),
      routeSettings: const RouteSettings(name: '/lyrics'),
      builder: (_) => LyricsSheet(audioHandler: audioHandler),
    );
  }

  @override
  State<LyricsSheet> createState() => _LyricsSheetState();
}

class _LyricsSheetState extends State<LyricsSheet> {
  final _store = SongLyricsStore.instance;
  final _data = GetIt.instance<StationDataService>();
  StreamSubscription<Station?>? _subscription;
  Station? _station;

  /// The station the sheet opened on; another one closes it.
  late final Object? _stationId;
  bool _closing = false;

  @override
  void initState() {
    super.initState();
    _station = widget.audioHandler.currentStation.valueOrNull;
    _stationId = _station?.id;
    _subscription =
        widget.audioHandler.currentStation.stream.listen(_onStation);
    _store.addListener(_onStore);
    _load();
  }

  @override
  void dispose() {
    _subscription?.cancel();
    _store.removeListener(_onStore);
    super.dispose();
  }

  void _onStation(Station? station) {
    // Another station has another song: its lyrics are not these.
    if (station?.id != _stationId) return _close();
    setState(() => _station = station);
    _load();
  }

  void _onStore() => setState(() {});

  /// Loads the shown song's lyrics; tried again when it failed before.
  void _load() {
    final station = _station;
    if (station != null && SongLyricsStore.hasLyrics(station)) {
      unawaited(_store.load(station.songId));
    }
  }

  void _close() {
    if (_closing || !mounted) return;
    _closing = true;
    final route = ModalRoute.of(context);
    if (route == null) return;
    // Something opened over the sheet stays; only the sheet goes.
    if (route.isCurrent) {
      Navigator.of(context).pop();
    } else {
      Navigator.of(context).removeRoute(route);
    }
  }

  DateTime _heardNow() => _data.playedCutoffFor(_stationId as int);

  @override
  Widget build(BuildContext context) {
    final station = _station;
    final colors = _LyricsColors.of(context);
    return FractionallySizedBox(
      heightFactor: 0.94,
      child: DecoratedBox(
        decoration: BoxDecoration(
          color: colors.background,
          borderRadius: const BorderRadius.vertical(top: Radius.circular(20)),
          border: colors.edge == null ? null : Border.all(color: colors.edge!),
        ),
        child: Column(
          children: [
            const _Grabber(),
            if (station != null)
              MediaQuery.withClampedTextScaling(
                maxScaleFactor: 2.0,
                child: _SongHeader(station: station, onClose: _close),
              ),
            Expanded(
              child: Stack(
                children: [
                  Positioned.fill(
                    child: station == null
                        ? const SizedBox.shrink()
                        : _content(station),
                  ),
                  _EdgeShades(color: colors.background),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _content(Station station) {
    final entry = SongLyricsStore.hasLyrics(station)
        ? _store.entryFor(station.songId)
        : null;
    final (state, child) = switch (entry) {
      LyricsLoaded(:final lyrics) when !lyrics.isEmpty => (
          'loaded',
          _lyricsOf(station, lyrics),
        ),
      LyricsLoading() => (
          'loading',
          const Center(
            child: CircularProgressIndicator(
                color: AppColors.primary, strokeWidth: 2.5),
          ),
        ),
      LyricsFailed() => (
          'failed',
          _LyricsMessage(
            'Nu am putut încărca versurile.',
            retry: _load,
          ),
        ),
      _ => ('none', const _LyricsMessage('Melodia aceasta nu are versuri.')),
    };
    // Another song's words, or the words after the spinner, fade in as an
    // image of themselves, never as a live layer.
    return AnimatedSwitcher(
      duration: const Duration(milliseconds: 250),
      transitionBuilder: (child, animation) =>
          SnapshotFadeTransition(opacity: animation, child: child),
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

  Widget _lyricsOf(Station station, SongLyrics lyrics) {
    final start = LyricsTiming.songStart(lyrics, station);
    if (lyrics.synced.isNotEmpty && start != null) {
      return SyncedLyricsView(
        lines: _oneNotePerPause(lyrics.synced),
        songStart: start,
        rate: LyricsTiming.rate(lyrics, station),
        heardNow: _heardNow,
      );
    }
    return PlainLyricsView(verses: lyrics.verses);
  }

  /// The lines without an empty one right after another: LRC files often
  /// mark a long pause twice, which would show two notes. The first note
  /// then lasts the whole pause.
  static List<LyricLine> _oneNotePerPause(List<LyricLine> lines) => [
        for (final (i, line) in lines.indexed)
          if (line.text.isNotEmpty || i == 0 || lines[i - 1].text.isNotEmpty)
            line,
      ];
}

/// The sheet's colors: a flat wine in the dark theme and white in the light
/// one, so the edge shades blend in.
@immutable
class _LyricsColors {
  const _LyricsColors({
    required this.background,
    required this.text,
    required this.dimText,
    this.edge,
  });

  factory _LyricsColors.of(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    return isDark
        ? _LyricsColors(
            background: AppColors.lyricsSheetDark,
            text: AppColors.darkText,
            dimText: AppColors.darkText.withValues(alpha: 0.4),
            // A faint rim that lifts the dark sheet off the dark player.
            edge: Colors.white.withValues(alpha: 0.09),
          )
        : _LyricsColors(
            background: AppColors.lightSurface,
            text: AppColors.lightText,
            dimText: AppColors.lightText.withValues(alpha: 0.3),
          );
  }

  final Color background;

  /// The words, and the line being sung.
  final Color text;

  /// The synced lines not being sung.
  final Color dimText;
  final Color? edge;
}

class _Grabber extends StatelessWidget {
  const _Grabber();

  @override
  Widget build(BuildContext context) {
    final onSurface = Theme.of(context).colorScheme.onSurface;
    final isDark = Theme.of(context).brightness == Brightness.dark;
    return Padding(
      padding: const EdgeInsets.only(top: 8, bottom: 4),
      child: Container(
        width: 36,
        height: 4,
        decoration: BoxDecoration(
          color: onSurface.withValues(alpha: isDark ? 0.35 : 0.22),
          borderRadius: const BorderRadius.all(Radius.circular(2)),
        ),
      ),
    );
  }
}

/// The song on top: its artwork, title and artist (the station without
/// one), and the close button. Another song comes in over the last.
class _SongHeader extends StatelessWidget {
  const _SongHeader({required this.station, required this.onClose});

  final Station station;
  final VoidCallback onClose;

  static const double _artwork = 52;

  @override
  Widget build(BuildContext context) {
    final title = station.songTitle.isEmpty
        ? station.displayTitle
        : station.songTitle;
    final subtitle = station.songArtist.isEmpty
        ? station.displayTitle
        : station.songArtist;
    final pixels = (_artwork * MediaQuery.devicePixelRatioOf(context)).ceil();
    final theme = Theme.of(context);
    return Padding(
      padding: const EdgeInsets.fromLTRB(20, 4, 8, 8),
      child: Row(
        children: [
          Expanded(
            child: AnimatedSwitcher(
              duration: const Duration(milliseconds: 250),
              layoutBuilder: (current, previous) => Stack(
                alignment: AlignmentDirectional.centerStart,
                children: [...previous, if (current != null) current],
              ),
              child: Row(
                key: ValueKey('${station.songId}-$title'),
                children: [
                  ClipRRect(
                    borderRadius: const BorderRadius.all(
                        Radius.circular(AppRadius.thumbnail)),
                    child: SizedBox.square(
                      dimension: _artwork,
                      child: station.displayThumbnail(
                          cacheWidth: pixels, sourceWidth: pixels),
                    ),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Text(
                          title,
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(
                            fontSize: 17,
                            fontWeight: FontWeight.bold,
                          ),
                        ),
                        const SizedBox(height: 2),
                        Text(
                          subtitle,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            fontSize: 14,
                            color: theme.textSecondary,
                          ),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
          ),
          IconButton(
            tooltip: 'Închide',
            onPressed: onClose,
            icon: Icon(Icons.close,
                color: theme.colorScheme.onSurfaceVariant),
          ),
        ],
      ),
    );
  }
}

/// A message where the words would be, with a retry when they failed to
/// load.
class _LyricsMessage extends StatelessWidget {
  const _LyricsMessage(this.text, {this.retry});

  final String text;
  final VoidCallback? retry;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Center(
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 32),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Text(
              text,
              textAlign: TextAlign.center,
              style: TextStyle(
                fontSize: 17,
                fontWeight: FontWeight.w600,
                color: theme.textSecondary,
              ),
            ),
            if (retry != null) ...[
              const SizedBox(height: 12),
              TextButton(
                onPressed: retry,
                child: const Text('Încearcă din nou'),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

/// The words fade out at the top and the bottom: painted shades of the
/// sheet's color over the lines, never a mask layer over them.
class _EdgeShades extends StatelessWidget {
  const _EdgeShades({required this.color});

  final Color color;

  @override
  Widget build(BuildContext context) {
    return IgnorePointer(
      child: Column(
        children: [
          _Shade(color: color, height: 24, fromTop: true),
          const Spacer(),
          _Shade(color: color, height: 48, fromTop: false),
        ],
      ),
    );
  }
}

class _Shade extends StatelessWidget {
  const _Shade({
    required this.color,
    required this.height,
    required this.fromTop,
  });

  final Color color;
  final double height;
  final bool fromTop;

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      height: height,
      width: double.infinity,
      child: DecoratedBox(
        decoration: BoxDecoration(
          gradient: LinearGradient(
            begin: fromTop ? Alignment.topCenter : Alignment.bottomCenter,
            end: fromTop ? Alignment.bottomCenter : Alignment.topCenter,
            colors: [color, color.withValues(alpha: 0)],
          ),
        ),
      ),
    );
  }
}

// MARK: - Synced

/// Lines lit as they are sung, kept a third of the way down as the song
/// goes on.
class SyncedLyricsView extends StatefulWidget {
  const SyncedLyricsView({
    super.key,
    required this.lines,
    required this.songStart,
    this.rate = 1,
    required this.heardNow,
  });

  final List<LyricLine> lines;

  /// When the song started on the station's timeline.
  final DateTime songStart;

  /// Seconds of the lines' timeline each second ([LyricsTiming.rate]).
  final double rate;

  /// The instant the listener hears now on that timeline: it follows the
  /// buffer and the pauses ([StationDataService.playedCutoffFor]).
  final DateTime Function() heardNow;

  @override
  State<SyncedLyricsView> createState() => _SyncedLyricsViewState();
}

class _SyncedLyricsViewState extends State<SyncedLyricsView> {
  late final List<GlobalKey> _keys =
      List.generate(widget.lines.length, (_) => GlobalKey());
  Timer? _clock;
  Timer? _resume;

  /// The line being sung; null in the introduction.
  int? _current;

  /// The listener drags through the lines: the song doesn't scroll them.
  bool _browsing = false;

  /// After the last drag, the lines follow the song again.
  static const _browseTimeout = Duration(seconds: 4);

  /// Where the sung line stands: a third of the way down.
  static const _anchor = 0.3;

  @override
  void initState() {
    super.initState();
    _current = _lineNow();
    _clock = Timer.periodic(const Duration(milliseconds: 200), (_) => _tick());
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) _show(_current ?? 0, animated: false);
    });
  }

  @override
  void dispose() {
    _clock?.cancel();
    _resume?.cancel();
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
    if (!_browsing) _show(line ?? 0, animated: true);
  }

  void _show(int line, {required bool animated}) {
    if (_keys.isEmpty) return;
    final target = _keys[line.clamp(0, _keys.length - 1)].currentContext;
    if (target == null) return;
    Scrollable.ensureVisible(
      target,
      alignment: _anchor,
      duration: animated ? const Duration(milliseconds: 400) : Duration.zero,
      curve: Curves.easeOutCubic,
    );
  }

  /// A drag takes over; once the lines settle, they follow the song again
  /// a few seconds later. The scrolls [_show] makes carry no drag.
  bool _onScroll(ScrollNotification notification) {
    if (notification is ScrollStartNotification &&
        notification.dragDetails != null) {
      _browsing = true;
      _resume?.cancel();
    } else if (notification is ScrollEndNotification && _browsing) {
      _resume?.cancel();
      _resume = Timer(_browseTimeout, _follow);
    }
    return false;
  }

  void _follow() {
    if (!mounted) return;
    _browsing = false;
    _show(_current ?? 0, animated: true);
  }

  @override
  Widget build(BuildContext context) {
    final colors = _LyricsColors.of(context);
    return NotificationListener<ScrollNotification>(
      onNotification: _onScroll,
      child: LayoutBuilder(
        builder: (context, box) => SingleChildScrollView(
          primary: false,
          // The first line stands at the anchor before any scroll, and the
          // last one can reach it.
          padding: EdgeInsets.fromLTRB(
            24,
            box.maxHeight * _anchor,
            24,
            box.maxHeight * (1 - _anchor),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              for (final (i, line) in widget.lines.indexed)
                _SyncedLine(
                  key: _keys[i],
                  text: line.text,
                  color: i == _current ? colors.text : colors.dimText,
                ),
            ],
          ),
        ),
      ),
    );
  }
}

/// One synced line; a pause in the singing shows as a note. Lit or dimmed
/// by its color alone, never an opacity layer.
class _SyncedLine extends StatelessWidget {
  const _SyncedLine({super.key, required this.text, required this.color});

  final String text;
  final Color color;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 7),
      child: AnimatedDefaultTextStyle(
        duration: const Duration(milliseconds: 250),
        curve: Curves.easeInOut,
        style: TextStyle(
          color: color,
          fontSize: 26,
          fontWeight: FontWeight.w700,
          height: 1.3,
        ),
        child: Text(text.isEmpty ? '♪' : text),
      ),
    );
  }
}

// MARK: - Plain

/// The words verse by verse, to scroll through, select and copy.
class PlainLyricsView extends StatelessWidget {
  const PlainLyricsView({super.key, required this.verses});

  final List<String> verses;

  @override
  Widget build(BuildContext context) {
    final colors = _LyricsColors.of(context);
    final bottom = MediaQuery.viewPaddingOf(context).bottom;
    return SelectionArea(
      child: SingleChildScrollView(
        primary: false,
        padding: EdgeInsets.fromLTRB(24, 20, 24, 48 + bottom),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            for (final verse in verses)
              Padding(
                padding: const EdgeInsets.only(bottom: 24),
                child: Text(
                  verse,
                  style: TextStyle(
                    color: colors.text,
                    fontSize: 20,
                    fontWeight: FontWeight.w600,
                    height: 1.5,
                  ),
                ),
              ),
          ],
        ),
      ),
    );
  }
}
