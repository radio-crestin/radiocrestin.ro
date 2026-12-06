import 'package:extended_image/extended_image.dart';
import 'package:flutter/material.dart';

import 'package:get_it/get_it.dart';

import '../../services/playlist_controller.dart';
import '../../types/Station.dart';
import '../home/tv_home_text.dart';
import '../tv_playback_steps.dart';
import '../tv_theme.dart';
import '../widgets/tv_brand_mark.dart';
import '../widgets/tv_circle_button.dart';
import '../widgets/tv_marquee_text.dart';
import 'tv_player_model.dart';

/// Where a focusable of the player stands.
enum TvSpot { control, corner }

/// The player's focus: its buttons and its corner.
class TvPlayerFocus {
  final controls = List.generate(6, (i) => FocusNode(debugLabel: 'control-$i'),
      growable: false);
  final corner = List.generate(5, (i) => FocusNode(debugLabel: 'corner-$i'),
      growable: false);

  /// The player button last in focus: Up from the rows comes back to it.
  int lastControl = 1;

  static const previous = 0;
  static const play = 1;
  static const next = 2;
  static const like = 3;
  static const dislike = 4;
  static const lyrics = 5;

  static const list = 0;
  static const favorite = 1;
  static const share = 2;
  static const rest = 3;
  static const settings = 4;

  void dispose() {
    for (final node in [...controls, ...corner]) {
      node.dispose();
    }
  }
}

/// What the player's controls ask for.
class TvPlayerActions {
  const TvPlayerActions({
    required this.onArrow,
    required this.onList,
    required this.onLyrics,
    required this.onShare,
    required this.onRestNow,
    required this.onSettings,
  });

  final KeyEventResult Function(TvSpot spot, int index, TraversalDirection to)
      onArrow;
  final VoidCallback onList;
  final VoidCallback onLyrics;
  final VoidCallback onShare;
  final VoidCallback onRestNow;
  final VoidCallback onSettings;
}

/// The player at the top of the Android TV screen, as Apple TV's: the
/// brand top left; recent songs, favorite, share, screensaver and Settings
/// top right, each named under it; in the middle the artwork, the station
/// line (name, listeners, rating), one title line that slides when long,
/// the artist, and one line of buttons (previous, play, next, then like,
/// dislike and the song's lyrics).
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
  /// player's lines.
  final bool showsBody;
  final TvPlayerFocus focus;
  final TvPlayerActions actions;
  final bool nightModesOn;

  // Apple TV's `HomeLayout`, halved (1920×1080 points, 960×540 dp).

  /// The player's height: at rest only the first row shows under it.
  static const height = 320.0;

  /// The top fifth stays clear, so a video behind shows.
  static const contentTop = 108.0;
  static const artworkSide = 200.0;
  static const gap = 32.0;
  static const linesWidth = 360.0;

  /// The artwork and the lines stand in the middle of the screen: the
  /// page is the station that plays.
  static const leading = (960 - artworkSide - gap - linesWidth) / 2;
  static const textLeading = leading + artworkSide + gap;

  /// The buttons, under the lines; they reach over the first row's title
  /// line, as on Apple TV.
  static const controlsTop = contentTop + artworkSide;

  @override
  Widget build(BuildContext context) {
    final station = model.station;
    final body = station != null && showsBody;
    return Stack(
      clipBehavior: Clip.none,
      children: [
        const TvBrandInCorner(),
        Positioned(
          top: TvLook.topBarTop,
          right: TvLook.margin,
          child: _Corner(pane: this),
        ),
        if (body) ...[
          Positioned(
            top: contentTop,
            left: leading,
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

/// The top right corner, left to right: the recent songs (a playlist's
/// items), favorite, share, the screensaver and Settings, each in a slot
/// with its name under it. The slots touch: the names keep the buttons
/// apart.
class _Corner extends StatelessWidget {
  const _Corner({required this.pane});

  final TvPlayerPane pane;

  @override
  Widget build(BuildContext context) {
    final model = pane.model;
    final actions = pane.actions;
    final isPlaylist = model.isPlaylist;
    final nightOn = pane.nightModesOn;
    Widget slot(int i, IconData icon, String name, VoidCallback onPressed,
            {Color? tint}) =>
        _CornerSlot(
          // Keyed: the four slots that come with a station go in before
          // Settings, which must keep its own button (and its focus look).
          key: ValueKey(i),
          pane: pane,
          index: i,
          icon: icon,
          name: name,
          tint: tint,
          onPressed: onPressed,
        );
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        if (model.station != null) ...[
          slot(
            TvPlayerFocus.list,
            isPlaylist
                ? Icons.format_list_bulleted_rounded
                : Icons.queue_music_rounded,
            isPlaylist ? 'Listă de redare' : 'Melodii recente',
            actions.onList,
          ),
          slot(
            TvPlayerFocus.favorite,
            model.isFavorite
                ? Icons.favorite_rounded
                : Icons.favorite_border_rounded,
            model.isFavorite ? 'Favorit' : 'Adaugă la favorite',
            model.toggleFavorite,
            tint: model.isFavorite ? TvColors.primary : null,
          ),
          slot(TvPlayerFocus.share, Icons.ios_share_rounded, 'Distribuie',
              actions.onShare),
          slot(TvPlayerFocus.rest, Icons.auto_awesome_rounded,
              'Ecran de repaus', actions.onRestNow),
        ],
        // Pink while a night mode is on: its menu holds them.
        slot(
          TvPlayerFocus.settings,
          nightOn ? Icons.settings_rounded : Icons.settings_outlined,
          'Setări',
          actions.onSettings,
          tint: nightOn ? TvColors.primary : null,
        ),
      ],
    );
  }
}

/// A corner button, its name under it: secondary at rest, white in focus.
class _CornerSlot extends StatelessWidget {
  const _CornerSlot({
    super.key,
    required this.pane,
    required this.index,
    required this.icon,
    required this.name,
    required this.onPressed,
    this.tint,
  });

  final TvPlayerPane pane;
  final int index;
  final IconData icon;
  final String name;
  final VoidCallback onPressed;
  final Color? tint;

  /// Apple TV's 150 points: wide enough for the longest name.
  static const width = 75.0;

  @override
  Widget build(BuildContext context) {
    final node = pane.focus.corner[index];
    return SizedBox(
      width: width,
      child: Column(
        children: [
          TvCircleButton(
            icon: icon,
            label: name,
            size: TvLook.cornerButtonSide,
            tint: tint,
            focusNode: node,
            onArrow: (to) => pane.actions.onArrow(TvSpot.corner, index, to),
            onPressed: onPressed,
          ),
          const SizedBox(height: 7),
          ListenableBuilder(
            listenable: node,
            builder: (context, _) => AnimatedDefaultTextStyle(
              duration: TvLook.focusChange,
              style: TextStyle(
                color: node.hasFocus ? Colors.white : TvColors.textSecondary,
                fontSize: 10,
                fontWeight: FontWeight.w600,
              ),
              child: ExcludeSemantics(
                child: FittedBox(
                  fit: BoxFit.scaleDown,
                  child: Text(name, maxLines: 1),
                ),
              ),
            ),
          ),
        ],
      ),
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
            const SizedBox(width: TvLook.buttonGap),
            _LyricsButton(
              shows: model.hasLyrics,
              focusNode: focus.controls[TvPlayerFocus.lyrics],
              onArrow: from(TvPlayerFocus.lyrics),
              onPressed: actions.onLyrics,
            ),
          ],
        ],
      ),
    );
  }
}

/// Opens the heard song's lyrics, as Apple TV's `LyricsButton`. It keeps
/// its place when the song has none, empty and out of the focus's reach,
/// so nothing beside it moves from song to song.
class _LyricsButton extends StatelessWidget {
  const _LyricsButton({
    required this.shows,
    required this.focusNode,
    required this.onArrow,
    required this.onPressed,
  });

  final bool shows;
  final FocusNode focusNode;
  final KeyEventResult Function(TraversalDirection) onArrow;
  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) {
    return ExcludeFocus(
      excluding: !shows,
      child: ExcludeSemantics(
        excluding: !shows,
        child: AnimatedOpacity(
          opacity: shows ? 1 : 0,
          duration: TvLook.contentChange,
          curve: Curves.easeInOut,
          child: TvCircleButton(
            icon: Icons.lyrics_outlined,
            label: 'Versuri',
            size: TvLook.playerSmallSide,
            focusNode: focusNode,
            onArrow: onArrow,
            onPressed: onPressed,
          ),
        ),
      ),
    );
  }
}
