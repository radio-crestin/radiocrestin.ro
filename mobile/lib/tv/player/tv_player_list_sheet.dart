import 'package:extended_image/extended_image.dart';
import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';

import '../../services/playlist_controller.dart';
import '../../types/playlist_item.dart';
import '../tv_theme.dart';
import '../widgets/tv_focusable.dart';
import '../widgets/tv_playing_bars.dart';
import '../widgets/tv_sheet.dart';
import '../widgets/tv_youtube_search_sheet.dart';
import 'tv_player_model.dart';

/// "Melodii recente" (a playlist's "Listă de redare") in a sheet, as Apple
/// TV's from the top right corner: the page stays the station that plays.
///
/// A song opens its YouTube video, else its YouTube search, over the
/// sheet, which stays under it:
/// "Gata" or Back there comes back to the list, on the same song. An item
/// plays and closes the sheet. No "Gata" of its own: the list fills the
/// sheet and runs on, and Back closes it.
Future<void> showTvPlayerList(BuildContext context, TvPlayerModel model) {
  return showTvSheet<void>(
    context,
    builder: (context) => TvSheetPanel(
      width: _width,
      child: ListenableBuilder(
        listenable: model,
        builder: (context, _) => _PlayerList(model: model),
      ),
    ),
  );
}

// Apple TV's sheet, halved: 900 points wide; the list fills its height,
// about 8.5 rows.
const _width = 450.0;
const _rowHeight = 48.0;
const _visibleRows = 8.5;

class _PlayerList extends StatelessWidget {
  const _PlayerList({required this.model});

  final TvPlayerModel model;

  /// The songs that fill the sheet, and a few to spare below: fewer, and
  /// an older hour is fetched without waiting for the focus to go down.
  static final _rowsToFill = _visibleRows.ceil() + 3;

  /// How near the end the focus comes before an older hour is fetched.
  static const _rowsAhead = 4;

  @override
  Widget build(BuildContext context) {
    final rows = model.isPlaylist ? _items(context) : _songs(context);
    if (!model.isPlaylist) _keepFilled();
    final isWaiting = !model.isPlaylist &&
        (model.recentSongs == null ||
            model.isLoadingOlderSongs ||
            (rows.isEmpty && model.hasOlderSongs));
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          model.isPlaylist ? 'Listă de redare' : 'Melodii recente',
          style: const TextStyle(
              color: Colors.white, fontSize: 20, fontWeight: FontWeight.w800),
        ),
        const SizedBox(height: 14),
        SizedBox(
          height: _rowHeight * _visibleRows,
          child: rows.isEmpty
              ? (isWaiting ? const _Waiting() : const _Empty())
              : ClipRect(
                  clipper: const _RowsClip(),
                  child: ListView(
                    padding: const EdgeInsets.symmetric(vertical: 4),
                    clipBehavior: Clip.none,
                    children: [
                      ...rows,
                      if (model.isLoadingOlderSongs) const _LoadingRow(),
                    ],
                  ),
                ),
        ),
      ],
    );
  }

  /// Too few songs to fill the sheet: the hour before, after this frame.
  void _keepFilled() {
    final songs = model.recentSongs;
    if (songs == null || songs.length >= _rowsToFill) return;
    WidgetsBinding.instance
        .addPostFrameCallback((_) => model.loadOlderSongs());
  }

  List<Widget> _songs(BuildContext context) {
    final heardNow = model.heardNow();
    final songs = model.recentSongs ?? const [];
    return [
      for (final (i, song) in songs.indexed)
        _QuietRow(
          key: ValueKey(song.startedAt),
          autofocus: i == 0,
          // Near the end: the hour before comes in under it.
          onFocused: i >= songs.length - _rowsAhead
              ? model.loadOlderSongs
              : null,
          onSelect: () => showTvYoutubeSearch(context,
              title: song.title,
              artist: song.artist,
              youtubeUrl: song.youtubeUrl),
          thumbnailUrl: song.thumbnailUrl,
          title: song.title,
          subtitle: song.artist,
          trailing: tvSongAge(song.startedAt, heardNow),
          focusSign: Icons.smart_display_rounded,
        ),
    ];
  }

  List<Widget> _items(BuildContext context) {
    final current = model.playlistIndex;
    return [
      for (final (i, item) in model.playlistItems.indexed)
        _QuietRow(
          key: ValueKey(item.id),
          autofocus: i == (current < 0 ? 0 : current),
          onSelect: () {
            GetIt.instance<PlaylistController>().playItemAt(i);
            Navigator.of(context).pop();
          },
          thumbnailUrl: item.thumbnailUrl,
          title: item.title.isEmpty ? 'Fără titlu' : item.title,
          subtitle: _kind(item),
          trailing: '',
          isCurrent: i == current,
          isPlaying: i == current && model.isPlaying,
        ),
    ];
  }

  static String _kind(PlaylistItem item) {
    final kind = item.type.isYoutube
        ? 'YouTube'
        : item.type == PlaylistItemType.video
            ? 'Video'
            : 'Audio';
    final seconds = item.durationSeconds;
    if (seconds == null || seconds <= 0) return kind;
    final m = seconds ~/ 60;
    final s = (seconds % 60).toString().padLeft(2, '0');
    return '$kind · $m:$s';
  }
}

/// The list's edges: the rows scroll out under the title and the sheet's
/// bottom, while the row in focus, a little larger, still overhangs the
/// sides.
class _RowsClip extends CustomClipper<Rect> {
  const _RowsClip();

  static const _overhang = 16.0;

  @override
  Rect getClip(Size size) =>
      Rect.fromLTRB(-_overhang, 0, size.width + _overhang, size.height);

  @override
  bool shouldReclip(_RowsClip oldClipper) => false;
}

/// The songs on their way, where the list will be: it holds the focus,
/// so Back closes the sheet.
class _Waiting extends StatelessWidget {
  const _Waiting();

  @override
  Widget build(BuildContext context) {
    return const Focus(
      autofocus: true,
      child: Center(child: _Spinner()),
    );
  }
}

/// Under the last song while the hour before it loads.
class _LoadingRow extends StatelessWidget {
  const _LoadingRow();

  @override
  Widget build(BuildContext context) {
    return const SizedBox(
      height: _rowHeight,
      child: Center(child: _Spinner()),
    );
  }
}

class _Spinner extends StatelessWidget {
  const _Spinner();

  @override
  Widget build(BuildContext context) {
    return const SizedBox.square(
      dimension: 18,
      child: CircularProgressIndicator(
          color: TvColors.primary, strokeWidth: 2.5),
    );
  }
}

/// No songs: the sheet says so where its rows would start, as Apple TV's,
/// and keeps its size. It holds the focus, so Back closes the sheet.
class _Empty extends StatelessWidget {
  const _Empty();

  @override
  Widget build(BuildContext context) {
    return const Focus(
      autofocus: true,
      child: Align(
        alignment: Alignment.topLeft,
        child: Padding(
          padding: EdgeInsets.fromLTRB(8, 4, 8, 0),
          child: Text(
            'Nu sunt date disponibile',
            style: TextStyle(color: TvColors.textSecondary, fontSize: 13.5),
          ),
        ),
      ),
    );
  }
}

/// A row of the list, as Apple TV's `QuietRowStyle`: no plate at rest, its
/// words dimmed; a light plate in focus, dark words, a little larger. The
/// item that plays stands on a pink plate.
class _QuietRow extends StatelessWidget {
  const _QuietRow({
    super.key,
    required this.autofocus,
    required this.onSelect,
    required this.thumbnailUrl,
    required this.title,
    required this.subtitle,
    required this.trailing,
    this.focusSign,
    this.isCurrent = false,
    this.isPlaying = false,
    this.onFocused,
  });

  final bool autofocus;
  final VoidCallback onSelect;

  /// Called each time it takes the focus.
  final VoidCallback? onFocused;
  final String? thumbnailUrl;
  final String title;
  final String subtitle;
  final String trailing;
  final IconData? focusSign;
  final bool isCurrent;
  final bool isPlaying;

  @override
  Widget build(BuildContext context) {
    return TvFocusable(
      autofocus: autofocus,
      onSelect: onSelect,
      onFocusChange: (focused) {
        if (focused) onFocused?.call();
      },
      scrollIntoView: true,
      semanticLabel: '$title, $subtitle',
      builder: (context, focused, _) {
        final ink = focused
            ? const Color(0xFF1C1C1E)
            : isCurrent
                ? Colors.white
                : const Color(0x99FFFFFF);
        final plate = focused
            ? const Color(0xF2FFFFFF)
            : isCurrent
                ? TvColors.primary
                : const Color(0x00FFFFFF);
        final quietInk = ink.withValues(alpha: ink.a * 0.75);
        return Padding(
          padding: const EdgeInsets.only(bottom: 4),
          child: AnimatedScale(
            scale: focused ? 1.03 : 1,
            duration: const Duration(milliseconds: 180),
            child: AnimatedContainer(
              duration: const Duration(milliseconds: 180),
              height: _rowHeight - 4,
              padding: const EdgeInsets.symmetric(horizontal: 8),
              decoration: BoxDecoration(
                color: plate,
                borderRadius: BorderRadius.circular(8),
              ),
              child: Row(
                children: [
                  _Thumbnail(url: thumbnailUrl, isPlaying: isPlaying),
                  const SizedBox(width: 10),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      mainAxisAlignment: MainAxisAlignment.center,
                      children: [
                        Text(title,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(
                                color: ink,
                                fontSize: 13.5,
                                fontWeight: FontWeight.w600)),
                        if (subtitle.isNotEmpty)
                          Text(subtitle,
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: TextStyle(color: quietInk, fontSize: 11)),
                      ],
                    ),
                  ),
                  if (trailing.isNotEmpty) ...[
                    const SizedBox(width: 8),
                    Text(trailing,
                        style: TextStyle(color: quietInk, fontSize: 11)),
                  ],
                  if (focusSign != null && focused) ...[
                    const SizedBox(width: 6),
                    Icon(focusSign, size: 15, color: ink),
                  ],
                ],
              ),
            ),
          ),
        );
      },
    );
  }
}

class _Thumbnail extends StatelessWidget {
  const _Thumbnail({required this.url, required this.isPlaying});

  final String? url;
  final bool isPlaying;

  @override
  Widget build(BuildContext context) {
    final url = this.url;
    return Container(
      width: 32,
      height: 32,
      decoration: BoxDecoration(
        color: TvColors.surfaceVariant,
        borderRadius: BorderRadius.circular(5),
      ),
      clipBehavior: Clip.antiAlias,
      child: Stack(
        fit: StackFit.expand,
        children: [
          const Icon(Icons.music_note_rounded,
              size: 14, color: TvColors.textTertiary),
          if (url != null && url.isNotEmpty)
            ExtendedImage.network(url,
                cache: true, cacheWidth: 96, fit: BoxFit.cover),
          if (isPlaying)
            const ColoredBox(
              color: Color(0x80000000),
              child: Center(child: TvPlayingBars(isPlaying: true, height: 12)),
            ),
        ],
      ),
    );
  }
}
