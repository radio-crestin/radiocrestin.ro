import 'package:extended_image/extended_image.dart';
import 'package:flutter/material.dart';

import 'package:get_it/get_it.dart';

import '../../services/playlist_controller.dart';
import '../../types/Station.dart';
import '../../types/playlist_item.dart';
import '../home/tv_home_text.dart';
import '../tv_playback_steps.dart';
import '../tv_theme.dart';
import '../widgets/tv_brand_mark.dart';
import '../widgets/tv_circle_button.dart';
import '../widgets/tv_focusable.dart';
import '../widgets/tv_marquee_text.dart';
import '../widgets/tv_playing_bars.dart';
import 'tv_player_model.dart';

/// Where a focusable of the player stands.
enum TvSpot { control, corner, side }

/// The player's focus: its buttons, its corner and its side list.
class TvPlayerFocus {
  final controls = List.generate(
      5, (i) => FocusNode(debugLabel: 'control-$i'),
      growable: false);
  final corner = List.generate(
      5, (i) => FocusNode(debugLabel: 'corner-$i'),
      growable: false);
  final Map<int, FocusNode> _side = {};

  /// The player button last in focus: Up from the rows comes back to it.
  int lastControl = 1;

  static const previous = 0;
  static const play = 1;
  static const next = 2;
  static const like = 3;
  static const dislike = 4;

  static const favorite = 0;
  static const share = 1;
  static const rest = 2;
  static const night = 3;
  static const settings = 4;

  FocusNode side(int index) =>
      _side.putIfAbsent(index, () => FocusNode(debugLabel: 'side-$index'));

  void dispose() {
    for (final node in [...controls, ...corner, ..._side.values]) {
      node.dispose();
    }
  }
}

/// What the player's controls ask for.
class TvPlayerActions {
  const TvPlayerActions({
    required this.onArrow,
    required this.onShare,
    required this.onRestNow,
    required this.onNightModes,
    required this.onSettings,
    required this.onOpenSong,
    required this.onPlayItem,
  });

  final KeyEventResult Function(TvSpot spot, int index, TraversalDirection to)
      onArrow;
  final VoidCallback onShare;
  final VoidCallback onRestNow;
  final VoidCallback onNightModes;
  final VoidCallback onSettings;
  final ValueChanged<TvRecentSong> onOpenSong;
  final ValueChanged<int> onPlayItem;
}

/// The player at the top of the Android TV screen, as Apple TV's: the
/// brand top left; favorite, share, screensaver, night modes and Settings
/// top right; the artwork, the station line (name, listeners, rating),
/// one title line that slides when long, the artist, and one line of
/// buttons (previous, play, next, then like and dislike); on the right
/// the station's recent songs, or a playlist's items.
///
/// Laid out from the top at fixed places, so nothing moves from one
/// station or song to the next.
class TvPlayerPane extends StatelessWidget {
  const TvPlayerPane({
    super.key,
    required this.model,
    required this.focus,
    required this.actions,
    required this.nightModesOn,
    this.showsBody = true,
  });

  final TvPlayerModel model;

  /// False while a YouTube clip's "up next" card stands in for the
  /// player's lines and list.
  final bool showsBody;
  final TvPlayerFocus focus;
  final TvPlayerActions actions;
  final bool nightModesOn;

  // Apple TV's `HomeLayout`, halved (1920×1080 points, 960×540 dp).

  /// The player's height: at rest only the first row shows under it.
  static const height = 320.0;

  /// The top fifth stays clear, so a video behind shows.
  static const contentTop = 108.0;
  static const artworkSide = 160.0;
  static const textLeading = TvLook.margin + artworkSide + 22;
  static const sideLeading = 610.0;
  static const sideWidth = 960 - TvLook.margin - sideLeading;
  static const linesWidth = sideLeading - textLeading - 28;
  static const controlsTop = contentTop + artworkSide;

  @override
  Widget build(BuildContext context) {
    final station = model.station;
    final body = station != null && showsBody;
    return Stack(
      children: [
        const Positioned(
          top: TvLook.topBarTop + 5,
          left: TvLook.margin,
          child: TvBrandMark(),
        ),
        Positioned(
          top: TvLook.topBarTop,
          right: TvLook.margin,
          child: _Corner(pane: this),
        ),
        if (body) ...[
          Positioned(
            top: contentTop,
            left: TvLook.margin,
            child: _Artwork(model: model),
          ),
          Positioned(
            top: contentTop,
            left: textLeading,
            width: linesWidth,
            child: _Info(pane: this, station: station),
          ),
          if (model.isPlaylist)
            const Positioned(
              top: controlsTop - 33,
              left: textLeading,
              width: linesWidth,
              child: _Progress(),
            ),
          Positioned(
            top: controlsTop,
            left: textLeading,
            child: _Buttons(pane: this),
          ),
          Positioned(
            top: contentTop - 9,
            left: sideLeading,
            width: sideWidth,
            height: controlsTop + TvLook.playerPlaySide - contentTop + 9,
            child: model.isPlaylist
                ? _PlaylistItems(pane: this)
                : _RecentSongs(pane: this),
          ),
        ],
      ],
    );
  }
}

/// A playlist item's progress over the buttons: a thin track, the time
/// played and the length.
class _Progress extends StatelessWidget {
  const _Progress();

  static String _time(Duration d) {
    final m = d.inMinutes;
    final s = (d.inSeconds % 60).toString().padLeft(2, '0');
    return '$m:$s';
  }

  @override
  Widget build(BuildContext context) {
    final playlist = GetIt.instance<PlaylistController>();
    return StreamBuilder<Duration>(
      stream: playlist.position.stream,
      initialData: playlist.position.value,
      builder: (context, snapshot) {
        final length = playlist.duration.value ?? Duration.zero;
        if (length <= Duration.zero) return const SizedBox.shrink();
        final at = snapshot.data ?? Duration.zero;
        final share =
            (at.inMilliseconds / length.inMilliseconds).clamp(0.0, 1.0);
        const style = TextStyle(color: TvColors.textSecondary, fontSize: 10);
        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            ClipRRect(
              borderRadius: BorderRadius.circular(2),
              child: LinearProgressIndicator(
                value: share,
                minHeight: 4,
                color: TvColors.primary,
                backgroundColor: const Color(0x33FFFFFF),
              ),
            ),
            const SizedBox(height: 4),
            Row(
              children: [
                Text(_time(at), style: style),
                const Spacer(),
                Text(_time(length), style: style),
              ],
            ),
          ],
        );
      },
    );
  }
}

class _Corner extends StatelessWidget {
  const _Corner({required this.pane});

  final TvPlayerPane pane;

  @override
  Widget build(BuildContext context) {
    final model = pane.model;
    final focus = pane.focus;
    final actions = pane.actions;
    KeyEventResult Function(TraversalDirection) from(int i) =>
        (to) => actions.onArrow(TvSpot.corner, i, to);
    Widget button(int i, IconData icon, String label, VoidCallback onPressed,
            {Color? tint}) =>
        Padding(
          padding: EdgeInsets.only(left: i == 0 ? 0 : TvLook.buttonGap),
          child: TvCircleButton(
            icon: icon,
            label: label,
            size: TvLook.playerSmallSide,
            tint: tint,
            focusNode: focus.corner[i],
            onArrow: from(i),
            onPressed: onPressed,
          ),
        );
    return Row(
      children: [
        if (model.station != null) ...[
          button(
            TvPlayerFocus.favorite,
            model.isFavorite
                ? Icons.favorite_rounded
                : Icons.favorite_border_rounded,
            model.isFavorite ? 'Elimină din favorite' : 'Adaugă la favorite',
            model.toggleFavorite,
            tint: model.isFavorite ? TvColors.primary : null,
          ),
          button(TvPlayerFocus.share, Icons.ios_share_rounded, 'Distribuie',
              actions.onShare),
          button(TvPlayerFocus.rest, Icons.auto_awesome_rounded,
              'Ecran de repaus', actions.onRestNow),
          button(
            TvPlayerFocus.night,
            pane.nightModesOn ? Icons.bedtime_rounded : Icons.bedtime_outlined,
            'Moduri de noapte',
            actions.onNightModes,
            tint: pane.nightModesOn ? TvColors.primary : null,
          ),
        ],
        button(TvPlayerFocus.settings, Icons.settings_rounded, 'Setări',
            actions.onSettings),
      ],
    );
  }
}

class _Artwork extends StatelessWidget {
  const _Artwork({required this.model});

  final TvPlayerModel model;

  @override
  Widget build(BuildContext context) {
    final station = model.station!;
    final thumb = model.isPlaylist ? model.playlistItem?.thumbnailUrl : null;
    return Container(
      width: TvPlayerPane.artworkSide,
      height: TvPlayerPane.artworkSide,
      decoration: BoxDecoration(
        color: TvColors.surfaceVariant,
        borderRadius: BorderRadius.circular(11),
        boxShadow: const [
          BoxShadow(
              color: Color(0x99000000), blurRadius: 32, offset: Offset(0, 12)),
        ],
      ),
      clipBehavior: Clip.antiAlias,
      child: AnimatedSwitcher(
        duration: const Duration(milliseconds: 400),
        child: thumb != null && thumb.isNotEmpty
            ? ExtendedImage.network(thumb,
                key: ValueKey(thumb),
                cache: true,
                cacheWidth: 400,
                fit: BoxFit.cover)
            : KeyedSubtree(
                key: ValueKey('station-${station.id}'),
                child:
                    station.displayThumbnail(cacheWidth: 400, sourceWidth: 400),
              ),
      ),
    );
  }
}

class _Info extends StatelessWidget {
  const _Info({required this.pane, required this.station});

  final TvPlayerPane pane;
  final Station station;

  @override
  Widget build(BuildContext context) {
    final model = pane.model;
    final item = model.isPlaylist ? model.playlistItem : null;
    final isRadio = !station.isTv && !station.isPlaylist;
    final hasSong = isRadio && station.songTitle.isNotEmpty;
    // Apple TV's `HomeHeroText.title` and `subtitle`.
    final title = item?.title ?? (hasSong ? station.songTitle : station.title);
    final subtitle = hasSong
        ? station.songArtist
        : isRadio
            ? ''
            : TvHomeText.cardSubtitle(station);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        _StationLine(model: model, station: station),
        const SizedBox(height: 4),
        AnimatedSwitcher(
          duration: TvLook.contentChange,
          layoutBuilder: _topLeft,
          child: TvMarqueeText(
            title,
            key: ValueKey(title),
            style: const TextStyle(
              color: Colors.white,
              fontSize: 28,
              fontWeight: FontWeight.w800,
            ),
          ),
        ),
        const SizedBox(height: 3),
        SizedBox(
          height: 20,
          child: AnimatedSwitcher(
            duration: TvLook.contentChange,
            layoutBuilder: _topLeft,
            child: Text(
              subtitle,
              key: ValueKey(subtitle),
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(
                  color: TvColors.textSecondary, fontSize: 15.5),
            ),
          ),
        ),
      ],
    );
  }

  static Widget _topLeft(Widget? current, List<Widget> previous) => Stack(
        alignment: Alignment.topLeft,
        children: [...previous, if (current != null) current],
      );
}

/// "RVE SUCEAVA  🎧 73  ★★★★☆ (59)", or a playlist's "2 / 5".
class _StationLine extends StatelessWidget {
  const _StationLine({required this.model, required this.station});

  final TvPlayerModel model;
  final Station station;

  static const _style = TextStyle(
    color: TvColors.textSecondary,
    fontSize: 11.5,
    fontWeight: FontWeight.w700,
    letterSpacing: 1,
  );

  @override
  Widget build(BuildContext context) {
    final listeners = (station.totalListeners as int?) ?? 0;
    final rating = station.averageRating;
    final count = model.playlistItems.length;
    return SizedBox(
      height: 16,
      child: Row(
        children: [
          Flexible(
            child: Text(
              (station.title as String).toUpperCase(),
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: _style,
            ),
          ),
          if (model.isPlaylist && count > 0 && model.playlistIndex >= 0) ...[
            const SizedBox(width: 10),
            Text('${model.playlistIndex + 1} / $count',
                style: _style.copyWith(color: TvLook.primaryBright)),
          ],
          if (listeners > 0) ...[
            const SizedBox(width: 10),
            const Icon(Icons.headphones_rounded,
                size: 12, color: TvColors.textSecondary),
            const SizedBox(width: 3),
            Text('$listeners', style: _style.copyWith(letterSpacing: 0)),
          ],
          if (rating > 0) ...[
            const SizedBox(width: 10),
            _Stars(rating: rating),
            const SizedBox(width: 4),
            Text('(${station.reviewCount})',
                style: _style.copyWith(
                    letterSpacing: 0, fontWeight: FontWeight.w500)),
          ],
        ],
      ),
    );
  }
}

class _Stars extends StatelessWidget {
  const _Stars({required this.rating});

  final double rating;

  @override
  Widget build(BuildContext context) {
    return Row(
      children: [
        for (var i = 1; i <= 5; i++)
          Icon(
            rating >= i
                ? Icons.star_rounded
                : rating >= i - 0.5
                    ? Icons.star_half_rounded
                    : Icons.star_outline_rounded,
            size: 13,
            color: const Color(0xFFFFCC00),
          ),
      ],
    );
  }
}

class _Buttons extends StatelessWidget {
  const _Buttons({required this.pane});

  final TvPlayerPane pane;

  @override
  Widget build(BuildContext context) {
    final model = pane.model;
    final focus = pane.focus;
    final actions = pane.actions;
    KeyEventResult Function(TraversalDirection) from(int i) =>
        (to) => actions.onArrow(TvSpot.control, i, to);
    final canRate = !model.isPlaylist && (model.station?.songId ?? -1) > 0;
    return SizedBox(
      height: TvLook.playerPlaySide,
      child: Row(
        children: [
          TvCircleButton(
            icon: Icons.fast_rewind_rounded,
            label: model.isPlaylist ? 'Anterior' : 'Postul anterior',
            focusNode: focus.controls[TvPlayerFocus.previous],
            onArrow: from(TvPlayerFocus.previous),
            onPressed: TvPlaybackSteps.previous,
          ),
          const SizedBox(width: TvLook.buttonGap),
          TvCircleButton(
            icon: model.showsPause
                ? Icons.pause_rounded
                : Icons.play_arrow_rounded,
            label: model.showsPause ? 'Pauză' : 'Redă',
            size: TvLook.playerPlaySide,
            isPrimary: true,
            isLoading: model.isConnecting,
            focusNode: focus.controls[TvPlayerFocus.play],
            onArrow: from(TvPlayerFocus.play),
            onPressed: model.togglePlayback,
          ),
          const SizedBox(width: TvLook.buttonGap),
          TvCircleButton(
            icon: Icons.fast_forward_rounded,
            label: model.isPlaylist ? 'Următorul' : 'Postul următor',
            focusNode: focus.controls[TvPlayerFocus.next],
            onArrow: from(TvPlayerFocus.next),
            onPressed: TvPlaybackSteps.next,
          ),
          if (canRate) ...[
            const SizedBox(width: TvLook.playerGroupGap),
            TvCircleButton(
              icon: model.like == 1
                  ? Icons.thumb_up_rounded
                  : Icons.thumb_up_outlined,
              label: 'Apreciază',
              size: TvLook.playerSmallSide,
              tint: model.like == 1 ? TvColors.primary : null,
              focusNode: focus.controls[TvPlayerFocus.like],
              onArrow: from(TvPlayerFocus.like),
              onPressed: model.toggleLike,
            ),
            const SizedBox(width: TvLook.buttonGap),
            TvCircleButton(
              icon: model.like == -1
                  ? Icons.thumb_down_rounded
                  : Icons.thumb_down_outlined,
              label: 'Nu îmi place',
              size: TvLook.playerSmallSide,
              tint: model.like == -1 ? TvColors.primary : null,
              focusNode: focus.controls[TvPlayerFocus.dislike],
              onArrow: from(TvPlayerFocus.dislike),
              onPressed: model.toggleDislike,
            ),
          ],
        ],
      ),
    );
  }
}

/// The side column's heading and its quiet rows.
class _SideList extends StatelessWidget {
  const _SideList({required this.title, required this.rows});

  final String title;
  final List<Widget> rows;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(title,
            style: const TextStyle(
                color: TvColors.textSecondary,
                fontSize: 12.5,
                fontWeight: FontWeight.w700)),
        const SizedBox(height: 6),
        Expanded(
          child: ListView(
            padding: const EdgeInsets.symmetric(vertical: 4),
            physics: const NeverScrollableScrollPhysics(),
            clipBehavior: Clip.none,
            children: rows,
          ),
        ),
      ],
    );
  }
}

class _RecentSongs extends StatelessWidget {
  const _RecentSongs({required this.pane});

  final TvPlayerPane pane;

  @override
  Widget build(BuildContext context) {
    final songs = pane.model.recentSongs;
    if (songs == null || songs.isEmpty) return const SizedBox.shrink();
    final heardNow = pane.model.heardNow();
    return _SideList(
      title: 'Melodii recente',
      rows: [
        for (final (i, song) in songs.indexed)
          _QuietRow(
            focusNode: pane.focus.side(i),
            onArrow: (to) => pane.actions.onArrow(TvSpot.side, i, to),
            onSelect: () => pane.actions.onOpenSong(song),
            thumbnailUrl: song.thumbnailUrl,
            title: song.title,
            subtitle: song.artist,
            trailing: tvSongAge(song.startedAt, heardNow),
            focusSign: Icons.qr_code_rounded,
          ),
      ],
    );
  }
}

class _PlaylistItems extends StatelessWidget {
  const _PlaylistItems({required this.pane});

  final TvPlayerPane pane;

  @override
  Widget build(BuildContext context) {
    final model = pane.model;
    final items = model.playlistItems;
    if (items.isEmpty) return const SizedBox.shrink();
    return _SideList(
      title: 'Listă de redare',
      rows: [
        for (final (i, item) in items.indexed)
          _QuietRow(
            focusNode: pane.focus.side(i),
            onArrow: (to) => pane.actions.onArrow(TvSpot.side, i, to),
            onSelect: () => pane.actions.onPlayItem(i),
            thumbnailUrl: item.thumbnailUrl,
            title: item.title.isEmpty ? 'Fără titlu' : item.title,
            subtitle: _kind(item),
            trailing: '',
            isCurrent: i == model.playlistIndex,
            isPlaying: i == model.playlistIndex && model.isPlaying,
          ),
      ],
    );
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

/// A row of the side list, as Apple TV's `QuietRowStyle`: no plate at
/// rest, its words dimmed; a light plate in focus, dark words, a little
/// larger. The item that plays stands on a pink plate.
class _QuietRow extends StatelessWidget {
  const _QuietRow({
    required this.focusNode,
    required this.onArrow,
    required this.onSelect,
    required this.thumbnailUrl,
    required this.title,
    required this.subtitle,
    required this.trailing,
    this.focusSign,
    this.isCurrent = false,
    this.isPlaying = false,
  });

  final FocusNode focusNode;
  final KeyEventResult Function(TraversalDirection) onArrow;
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
      focusNode: focusNode,
      onArrow: onArrow,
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
        return Padding(
          padding: const EdgeInsets.only(bottom: 4),
          child: AnimatedScale(
            scale: focused ? 1.03 : 1,
            duration: const Duration(milliseconds: 180),
            child: AnimatedContainer(
              duration: const Duration(milliseconds: 180),
              height: 44,
              padding: const EdgeInsets.symmetric(horizontal: 8),
              decoration: BoxDecoration(
                color: plate,
                borderRadius: BorderRadius.circular(8),
              ),
              child: Row(
                children: [
                  _Thumbnail(url: thumbnailUrl, isPlaying: isPlaying),
                  const SizedBox(width: 8),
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
                                fontSize: 12.5,
                                fontWeight: FontWeight.w600)),
                        if (subtitle.isNotEmpty)
                          Text(subtitle,
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: TextStyle(
                                  color: ink.withValues(alpha: ink.a * 0.75),
                                  fontSize: 10.5)),
                      ],
                    ),
                  ),
                  if (trailing.isNotEmpty) ...[
                    const SizedBox(width: 8),
                    Text(trailing,
                        style: TextStyle(
                            color: ink.withValues(alpha: ink.a * 0.75),
                            fontSize: 10.5)),
                  ],
                  if (focusSign != null && focused) ...[
                    const SizedBox(width: 6),
                    Icon(focusSign, size: 14, color: ink),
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
      width: 30,
      height: 30,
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
                cache: true, cacheWidth: 90, fit: BoxFit.cover),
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
