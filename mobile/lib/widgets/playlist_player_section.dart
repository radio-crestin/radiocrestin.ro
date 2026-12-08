import 'dart:async';

import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';
import 'package:radio_crestin/theme.dart';
import 'package:rxdart/rxdart.dart';

import '../appAudioHandler.dart';
import '../services/playlist_controller.dart';
import '../types/playlist_item.dart';
import '../utils.dart';

// The playlist's parts of the full player, which lays a playlist station
// out as a radio: the same media box, title lines, seek bar slot, transport
// and actions in the same places. Here: what plays now
// (`PlaylistNowPlaying`), the seek bar (`PlaylistSeekBar`) and the items, in
// a sheet (`PlaylistItemsSheet`).

/// Formats a duration as `m:ss` (or `h:mm:ss` past an hour) for the seek
/// bar's labels and the items' lengths.
String formatPlaylistDuration(Duration d) {
  if (d.isNegative) d = Duration.zero;
  final totalSeconds = d.inSeconds;
  final hours = totalSeconds ~/ 3600;
  final minutes = (totalSeconds % 3600) ~/ 60;
  final seconds = totalSeconds % 60;
  final ss = seconds.toString().padLeft(2, '0');
  if (hours > 0) {
    final mm = minutes.toString().padLeft(2, '0');
    return '$hours:$mm:$ss';
  }
  return '$minutes:$ss';
}

/// What the full player shows of the playlist that plays: its item, where
/// that is in the list, and whether it is a YouTube clip.
@immutable
class PlaylistNowPlaying {
  const PlaylistNowPlaying({
    this.item,
    this.index = -1,
    this.count = 0,
    this.isYoutube = false,
  });

  static const none = PlaylistNowPlaying();

  final PlaylistItem? item;
  final int index;
  final int count;

  /// Whether [item] plays in the inline YouTube player.
  final bool isYoutube;

  /// "3 din 12", under the item's title; empty for a list of one.
  String get position =>
      count > 1 && index >= 0 ? '${index + 1} din $count' : '';

  /// What [controller] plays, now and as it changes.
  static Stream<PlaylistNowPlaying> watch(PlaylistController controller) =>
      Rx.combineLatest4(
        controller.currentItem,
        controller.currentIndex,
        controller.items,
        controller.isYoutubeContent,
        (PlaylistItem? item, int index, List<PlaylistItem> items,
                bool youtube) =>
            PlaylistNowPlaying(
          item: item,
          index: index,
          count: items.length,
          isYoutube: youtube && item != null,
        ),
      ).distinct(
        (a, b) =>
            a.item?.id == b.item?.id &&
            a.item?.title == b.item?.title &&
            a.index == b.index &&
            a.count == b.count &&
            a.isYoutube == b.isYoutube,
      );
}

/// The seek bar of a playlist's audio clip, for the slot every station's
/// player keeps under its title (the player sizes the slot): nothing for a
/// YouTube clip (it has its own) and for a video on the phone (its bar is
/// over the picture), so the transport under the slot never moves.
class PlaylistSeekBar extends StatefulWidget {
  const PlaylistSeekBar({super.key, required this.audioHandler});

  final AppAudioHandler audioHandler;

  @override
  State<PlaylistSeekBar> createState() => _PlaylistSeekBarState();
}

class _PlaylistSeekBarState extends State<PlaylistSeekBar> {
  final PlaylistController _controller = GetIt.instance<PlaylistController>();
  final List<StreamSubscription<dynamic>> _subs = [];

  PlaylistItem? _item;
  bool _isVideo = false;
  bool _isYoutube = false;
  bool _audioOnlyFallback = false;
  bool _onAirPlay = false;

  /// Audio and video clips can be sought; a YouTube clip has its player's
  /// own controls.
  bool get _hasSeekBar =>
      !_isYoutube &&
      (_item?.type == PlaylistItemType.audio ||
          _item?.type == PlaylistItemType.video);

  /// While a video shows on the phone its bar is the one over the picture;
  /// this one shows for audio, a video on AirPlay or fallen back to audio.
  bool get _visible =>
      _hasSeekBar && (!_isVideo || _onAirPlay || _audioOnlyFallback);

  @override
  void initState() {
    super.initState();
    final video = widget.audioHandler.videoService;
    _item = _controller.currentItem.value;
    _isVideo = _controller.isVideoContent.value;
    _isYoutube = _controller.isYoutubeContent.value;
    _audioOnlyFallback = widget.audioHandler.audioOnlyFallback.value;
    _onAirPlay = video.isOnAirPlay;
    void listen<T>(Stream<T> stream, void Function(T) apply) =>
        _subs.add(stream.listen((value) {
          if (mounted) setState(() => apply(value));
        }));
    listen(_controller.currentItem.stream, (v) => _item = v);
    listen(_controller.isVideoContent.stream, (v) => _isVideo = v);
    listen(_controller.isYoutubeContent.stream, (v) => _isYoutube = v);
    listen(widget.audioHandler.audioOnlyFallback.stream,
        (v) => _audioOnlyFallback = v);
    listen(video.onAirPlayStream, (v) => _onAirPlay = v);
  }

  @override
  void dispose() {
    for (final s in _subs) {
      s.cancel();
    }
    super.dispose();
  }

  /// Hidden, the bar leaves the tree; the player's slot keeps its room.
  /// Kept hidden in place, its slider's value indicator (an overlay) broke
  /// the semantics tree when the clip changed (a failed assertion).
  @override
  Widget build(BuildContext context) =>
      _visible ? _SeekBar(controller: _controller) : const SizedBox.shrink();
}

/// The elapsed time, the bar and the length on one line; a drag seeks.
class _SeekBar extends StatefulWidget {
  const _SeekBar({required this.controller});

  final PlaylistController controller;

  @override
  State<_SeekBar> createState() => _SeekBarState();
}

class _SeekBarState extends State<_SeekBar> {
  final List<StreamSubscription<dynamic>> _subs = [];
  Duration _position = Duration.zero;
  Duration? _duration;
  double? _dragValue;

  @override
  void initState() {
    super.initState();
    _position = widget.controller.position.value;
    _duration = widget.controller.duration.value;
    _subs.add(widget.controller.position.stream.listen((p) {
      if (mounted && _dragValue == null) setState(() => _position = p);
    }));
    _subs.add(widget.controller.duration.stream.listen((d) {
      if (mounted) setState(() => _duration = d);
    }));
  }

  @override
  void dispose() {
    for (final s in _subs) {
      s.cancel();
    }
    super.dispose();
  }

  void _seekTo(double value) {
    final to = Duration(milliseconds: value.round());
    widget.controller.seek(to);
    setState(() {
      _position = to;
      _dragValue = null;
    });
  }

  @override
  Widget build(BuildContext context) {
    final totalMs = _duration?.inMilliseconds ?? 0;
    final hasDuration = totalMs > 0;
    final positionMs = _position.inMilliseconds
        .clamp(0, hasDuration ? totalMs : _position.inMilliseconds)
        .toDouble();
    final maxValue = hasDuration ? totalMs.toDouble() : 1.0;
    final elapsed = formatPlaylistDuration(
        Duration(milliseconds: (_dragValue ?? positionMs).round()));
    final total = hasDuration ? formatPlaylistDuration(_duration!) : '--:--';

    return MediaQuery.withClampedTextScaling(
      maxScaleFactor: 1.35,
      child: Row(
        children: [
          Text(elapsed, style: _labelStyle(context)),
          Expanded(
            child: SliderTheme(
              data: SliderTheme.of(context).copyWith(
                trackHeight: 3.0,
                activeTrackColor: AppColors.primary,
                inactiveTrackColor: Theme.of(context)
                    .colorScheme
                    .onSurfaceVariant
                    .withValues(alpha: 0.25),
                thumbColor: AppColors.primary,
                overlayColor: AppColors.primary.withValues(alpha: 0.18),
                thumbShape:
                    const RoundSliderThumbShape(enabledThumbRadius: 6),
                overlayShape:
                    const RoundSliderOverlayShape(overlayRadius: 14),
              ),
              child: Slider(
                value: (_dragValue ?? positionMs).clamp(0.0, maxValue),
                max: maxValue,
                onChanged: hasDuration
                    ? (v) => setState(() => _dragValue = v)
                    : null,
                onChangeEnd: hasDuration ? _seekTo : null,
              ),
            ),
          ),
          Text(total, style: _labelStyle(context)),
        ],
      ),
    );
  }

  TextStyle _labelStyle(BuildContext context) => TextStyle(
        fontSize: 12,
        fontFeatures: const [FontFeature.tabularFigures()],
        color: Theme.of(context).colorScheme.onSurfaceVariant,
      );
}

/// The playlist's items in a sheet over the player, the one playing marked
/// and in view; a tap plays an item and closes the sheet. It follows the
/// list as it changes (the 5 s refresh, the next item starting).
class PlaylistItemsSheet extends StatefulWidget {
  const PlaylistItemsSheet({super.key, this.stationThumbnailUrl});

  /// The picture of an item without its own.
  final String? stationThumbnailUrl;

  static Future<void> show(
    BuildContext context, {
    String? stationThumbnailUrl,
  }) {
    return showModalBottomSheet(
      context: context,
      isScrollControlled: true,
      useSafeArea: true,
      backgroundColor: Colors.transparent,
      builder: (context) =>
          PlaylistItemsSheet(stationThumbnailUrl: stationThumbnailUrl),
    );
  }

  @override
  State<PlaylistItemsSheet> createState() => _PlaylistItemsSheetState();
}

class _PlaylistItemsSheetState extends State<PlaylistItemsSheet> {
  static const double _rowExtent = 64.0;

  final PlaylistController _controller = GetIt.instance<PlaylistController>();
  final List<StreamSubscription<dynamic>> _subs = [];
  late final ScrollController _list;

  List<PlaylistItem> _items = const [];
  int _currentIndex = -1;
  Set<int> _failedIds = const {};

  @override
  void initState() {
    super.initState();
    _items = _controller.items.value;
    _currentIndex = _controller.currentIndex.value;
    _failedIds = _controller.failedItemIds.value;
    // Opens on the item playing, with the one before it above.
    _list = ScrollController(initialScrollOffset: _offsetOf(_currentIndex));
    _subs.add(_controller.items.stream.listen((v) {
      if (mounted) setState(() => _items = v);
    }));
    _subs.add(_controller.failedItemIds.stream.listen((v) {
      if (mounted) setState(() => _failedIds = v);
    }));
    _subs.add(_controller.currentIndex.stream.skip(1).listen((v) {
      if (!mounted) return;
      setState(() => _currentIndex = v);
      _scrollToCurrent();
    }));
  }

  @override
  void dispose() {
    for (final s in _subs) {
      s.cancel();
    }
    _list.dispose();
    super.dispose();
  }

  double _offsetOf(int index) =>
      index <= 0 ? 0 : (index - 1) * _rowExtent;

  void _scrollToCurrent() {
    if (_currentIndex < 0 || !_list.hasClients) return;
    _list.animateTo(
      _offsetOf(_currentIndex).clamp(0.0, _list.position.maxScrollExtent),
      duration: const Duration(milliseconds: 300),
      curve: Curves.easeInOut,
    );
  }

  void _play(int index) {
    _controller.playItemAt(index);
    Navigator.of(context).pop();
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return ConstrainedBox(
      constraints: BoxConstraints(
        maxHeight: MediaQuery.sizeOf(context).height * 0.7,
      ),
      child: DecoratedBox(
        decoration: BoxDecoration(
          color: theme.scaffoldBackgroundColor,
          borderRadius: const BorderRadius.vertical(top: Radius.circular(20)),
        ),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const _SheetHeader(title: 'Listă de redare'),
            Flexible(child: _buildList(theme)),
          ],
        ),
      ),
    );
  }

  Widget _buildList(ThemeData theme) {
    if (_items.isEmpty) {
      return Padding(
        padding: const EdgeInsets.all(32),
        child: Text(
          'Lista este goală',
          style: TextStyle(color: theme.colorScheme.onSurfaceVariant),
        ),
      );
    }
    return ListView.builder(
      controller: _list,
      shrinkWrap: true,
      itemExtent: _rowExtent,
      padding: EdgeInsets.only(
        bottom: 12 + MediaQuery.paddingOf(context).bottom,
      ),
      itemCount: _items.length,
      itemBuilder: (context, index) {
        final item = _items[index];
        return _TrackRow(
          key: ValueKey('pl-row-${item.id}'),
          item: item,
          isCurrent: index == _currentIndex,
          hasFailed: _failedIds.contains(item.id),
          fallbackThumbnailUrl: widget.stationThumbnailUrl,
          onTap: () => _play(index),
        );
      },
    );
  }
}

/// The sheet's grabber, then its title with a close button.
class _SheetHeader extends StatelessWidget {
  const _SheetHeader({required this.title});

  final String title;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    return Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        Padding(
          padding: const EdgeInsets.only(top: 10, bottom: 6),
          child: Container(
            width: 36,
            height: 4,
            decoration: BoxDecoration(
              color: isDark ? Colors.white24 : Colors.black12,
              borderRadius: BorderRadius.circular(2),
            ),
          ),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(20, 4, 8, 4),
          child: Row(
            children: [
              Expanded(
                child: Text(
                  title,
                  style: theme.textTheme.titleLarge?.copyWith(
                    fontWeight: FontWeight.w700,
                    fontSize: 20,
                  ),
                ),
              ),
              IconButton(
                tooltip: 'Închide',
                icon: Icon(Icons.close,
                    size: 22, color: theme.colorScheme.onSurfaceVariant),
                onPressed: () => Navigator.of(context).pop(),
              ),
            ],
          ),
        ),
      ],
    );
  }
}

class _TrackRow extends StatelessWidget {
  const _TrackRow({
    super.key,
    required this.item,
    required this.isCurrent,
    required this.hasFailed,
    required this.fallbackThumbnailUrl,
    required this.onTap,
  });

  final PlaylistItem item;
  final bool isCurrent;

  /// True when this item failed to play — dims the row and shows an error icon.
  final bool hasFailed;
  final String? fallbackThumbnailUrl;
  final VoidCallback onTap;

  IconData get _typeIcon {
    switch (item.type) {
      case PlaylistItemType.video:
        return Icons.movie_outlined;
      case PlaylistItemType.youtube:
        return Icons.smart_display_outlined;
      case PlaylistItemType.youtubePlaylist:
        return Icons.playlist_play_rounded;
      case PlaylistItemType.audio:
        return Icons.music_note_rounded;
      case PlaylistItemType.unknown:
        return Icons.help_outline_rounded;
    }
  }

  @override
  Widget build(BuildContext context) {
    final thumb = (item.thumbnailUrl != null && item.thumbnailUrl!.isNotEmpty)
        ? item.thumbnailUrl!
        : (fallbackThumbnailUrl ?? '');
    final duration = item.durationSeconds != null && item.durationSeconds! > 0
        ? formatPlaylistDuration(Duration(seconds: item.durationSeconds!))
        : null;

    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 16.0, vertical: 4.0),
      child: Opacity(
        // Failed items dim so they read as unavailable but remain tappable
        // (a later tap can retry). The current row never dims.
        opacity: hasFailed && !isCurrent ? 0.45 : 1.0,
        child: Material(
        color: isCurrent
            ? Theme.of(context).cardColorSelected
            : Colors.transparent,
        borderRadius: const BorderRadius.all(Radius.circular(12)),
        child: InkWell(
          borderRadius: const BorderRadius.all(Radius.circular(12)),
          onTap: onTap,
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 8.0, vertical: 6.0),
            child: Row(
              children: [
                ClipRRect(
                  // Thumbnail image fills this clip with no gap, so it takes
                  // the small-thumbnail radius directly.
                  borderRadius: const BorderRadius.all(
                      Radius.circular(AppRadius.thumbnail)),
                  child: SizedBox(
                    width: 44,
                    height: 44,
                    child: thumb.isNotEmpty
                        ? Utils.displayImage(thumb, cache: true, cacheWidth: 96)
                        : const ColoredBox(
                            color: Color(0xFF2A2A2A),
                            child: Icon(Icons.music_note_rounded,
                                color: Colors.white38, size: 20),
                          ),
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Row(
                    children: [
                      if (isCurrent) ...[
                        const Icon(Icons.equalizer_rounded,
                            size: 15, color: AppColors.primary),
                        const SizedBox(width: 6),
                      ],
                      Expanded(
                        child: Text(
                          item.title.isNotEmpty ? item.title : 'Fără titlu',
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            fontSize: 14,
                            fontWeight:
                                isCurrent ? FontWeight.w700 : FontWeight.w500,
                            color: isCurrent
                                ? AppColors.primary
                                : Theme.of(context).colorScheme.onSurface,
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
                const SizedBox(width: 8),
                // Failed items show an error glyph in place of the type icon.
                Icon(hasFailed ? Icons.error_outline_rounded : _typeIcon,
                    size: 16,
                    color: hasFailed
                        ? AppColors.error
                        : Theme.of(context)
                            .colorScheme
                            .onSurfaceVariant
                            .withValues(alpha: 0.7)),
                if (duration != null) ...[
                  const SizedBox(width: 8),
                  Text(
                    duration,
                    style: TextStyle(
                      fontSize: 12,
                      fontFeatures: const [FontFeature.tabularFigures()],
                      color: Theme.of(context).colorScheme.onSurfaceVariant,
                    ),
                  ),
                ],
              ],
            ),
          ),
        ),
      ),
      ),
    );
  }
}
