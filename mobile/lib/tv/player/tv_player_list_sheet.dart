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
/// A song closes the sheet, then opens its YouTube search (two sheets
/// never stand at once); an item plays and closes it.
Future<void> showTvPlayerList(BuildContext context, TvPlayerModel model) async {
  final song = await showTvSheet<TvRecentSong>(
    context,
    builder: (context) => TvSheetPanel(
      width: _width,
      child: ListenableBuilder(
        listenable: model,
        builder: (context, _) => _PlayerList(model: model),
      ),
    ),
  );
  if (song == null || !context.mounted) return;
  await showTvYoutubeSearch(context, title: song.title, artist: song.artist);
}

// Apple TV's sheet, halved: 900 points wide, about 6.5 rows.
const _width = 450.0;
const _rowHeight = 48.0;
const _visibleRows = 6.5;

class _PlayerList extends StatelessWidget {
  const _PlayerList({required this.model});

  final TvPlayerModel model;

  @override
  Widget build(BuildContext context) {
    final rows = model.isPlaylist ? _items(context) : _songs(context);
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
              ? const _Empty()
              : ListView(
                  padding: const EdgeInsets.symmetric(vertical: 4),
                  clipBehavior: Clip.none,
                  children: rows,
                ),
        ),
      ],
    );
  }

  List<Widget> _songs(BuildContext context) {
    final heardNow = model.heardNow();
    return [
      for (final (i, song) in (model.recentSongs ?? const []).indexed)
        _QuietRow(
          autofocus: i == 0,
          onSelect: () => Navigator.of(context).pop(song),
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

/// No songs yet: the sheet says so and keeps its size; Back or the
/// barrier closes it.
class _Empty extends StatelessWidget {
  const _Empty();

  @override
  Widget build(BuildContext context) {
    return Focus(
      autofocus: true,
      child: const Center(
        child: Text(
          'Încă nu știm ce s-a cântat înainte.',
          style: TextStyle(color: TvColors.textSecondary, fontSize: 13),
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
    required this.autofocus,
    required this.onSelect,
    required this.thumbnailUrl,
    required this.title,
    required this.subtitle,
    required this.trailing,
    this.focusSign,
    this.isCurrent = false,
    this.isPlaying = false,
  });

  final bool autofocus;
  final VoidCallback onSelect;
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
