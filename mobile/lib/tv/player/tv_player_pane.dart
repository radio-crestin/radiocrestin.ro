import 'package:extended_image/extended_image.dart';
import 'package:flutter/material.dart';

import '../../types/Station.dart';
import '../home/tv_home_text.dart';
import '../tv_playback_steps.dart';
import '../tv_theme.dart';
import '../widgets/tv_brand_mark.dart';
import '../widgets/tv_circle_button.dart';
import '../widgets/tv_focusable.dart';
import '../widgets/tv_marquee_text.dart';
import 'tv_player_model.dart';
import 'tv_playlist_scrubber.dart';

/// The player's words stay readable over a bright picture or video.
const heroTextShadow = [
  Shadow(color: Color(0x99000000), blurRadius: 10, offset: Offset(0, 1)),
];

/// Where a focusable of the player stands.
enum TvSpot { control, corner, scrubber, playlistLine }

/// The player's focus: its buttons, a playlist item's progress bar over
/// them, the playlist's line over that, and its corner.
class TvPlayerFocus {
  final controls = List.generate(6, (i) => FocusNode(debugLabel: 'control-$i'),
      growable: false);
  final corner = List.generate(5, (i) => FocusNode(debugLabel: 'corner-$i'),
      growable: false);
  final scrubber = FocusNode(debugLabel: 'scrubber');
  final playlistLine = FocusNode(debugLabel: 'playlist-line');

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
    for (final node in [...controls, ...corner, scrubber, playlistLine]) {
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
    required this.sleepTimerRuns,
    this.showsBody = true,
    this.fading = kAlwaysDismissedAnimation,
  });

  final TvPlayerModel model;

  /// 0 with the page at its top, 1 once the first row is in focus
  /// ([TvLook.restingRowsDrop]): the player, its buttons,
  /// the brand and the corner fade and get a little smaller towards the
  /// artwork's top left corner, as Apple TV's.
  final Animation<double> fading;

  /// False while a YouTube clip's "up next" card stands in for the
  /// player's lines.
  final bool showsBody;
  final TvPlayerFocus focus;
  final TvPlayerActions actions;

  /// The sleep timer runs: the Settings button is pink.
  final bool sleepTimerRuns;

  // Apple TV's `HomeLayout`, halved (1920×1080 points, 960×540 dp).

  /// The player's height: tall enough that at rest only the top half of
  /// the first row's cards shows under it; the focus coming down scrolls
  /// the page up ([TvLook.restingRowsDrop]).
  static const height = 434.0;

  /// The artwork in the middle of the free room, between the corner
  /// buttons' bottom and the resting rows' title.
  static const contentTop = (_cornerBottom + height) / 2 - artworkSide / 2;
  static const _cornerBottom = TvLook.topBarTop + TvLook.cornerButtonSide;
  static const artworkSide = 220.0;
  static const gap = 36.0;

  /// The artwork a little in from the screen's margin.
  static const leading = TvLook.margin + 36;
  static const textLeading = leading + artworkSide + gap;

  /// The lines run to the screen's right margin.
  static const linesWidth = 960 - TvLook.margin - textLeading;

  /// The lines' height: the station's line (16) and its gap (4), the
  /// title (a 28 dp line), its gap (3) and the artist's line (20).
  static const linesHeight = 16 + 4 + 33 + 3 + 20;

  // The lines and the buttons, one group in the middle of the artwork's
  // height, as Apple TV's: as much room over it as under it, and the
  // golden ratio's smaller part of that between the lines and the buttons.
  static const _goldenRatio = 1.618;
  static const _groupRoom = artworkSide - linesHeight - TvLook.playerPlaySide;

  /// From the artwork's top to the station's line.
  static final linesInset =
      (_groupRoom / (2 + 1 / _goldenRatio)).roundToDouble();

  /// From the artist's line to the buttons.
  static final linesToControls = (linesInset / _goldenRatio).roundToDouble();

  /// From the top of the pane to the buttons.
  static final controlsTop =
      contentTop + linesInset + linesHeight + linesToControls;

  // A playlist's item has its progress bar between the lines and the
  // buttons: the same golden spacing around one more piece, the group
  // still in the middle of the artwork's height (the lines move up).

  /// The progress bar's height: its dot's box (16), a gap (1) and the
  /// times under it (13).
  static const scrubberHeight = 16.0 + 1 + 13;
  static const _scrubbingRoom = _groupRoom - scrubberHeight;
  static final _scrubbingLinesInset =
      (_scrubbingRoom / (2 + 2 / _goldenRatio)).roundToDouble();
  static final _scrubbingGap =
      (_scrubbingLinesInset / _goldenRatio).roundToDouble();

  /// From the top of the pane to a playlist item's progress bar.
  static final scrubberTop =
      contentTop + _scrubbingLinesInset + linesHeight + _scrubbingGap;

  /// From the top of the pane to the station's line.
  static double linesTop({required bool hasScrubber}) =>
      contentTop + (hasScrubber ? _scrubbingLinesInset : linesInset);

  /// From the top of the pane to the buttons.
  static double buttonsTop({required bool hasScrubber}) =>
      hasScrubber ? scrubberTop + scrubberHeight + _scrubbingGap : controlsTop;

  /// The lines and the buttons move to make room for a progress bar.
  static const _roomChange = Duration(milliseconds: 250);

  @override
  Widget build(BuildContext context) {
    final station = model.station;
    final body = station != null && showsBody;
    final fade = ReverseAnimation(fading);
    return AnimatedBuilder(
      animation: fading,
      builder: (context, child) => Transform.scale(
        scale: 1 - TvLook.playerFadeShrink * fading.value,
        alignment: Alignment.topLeft,
        origin: const Offset(leading, contentTop),
        child: child,
      ),
      child: _stack(fade, body, station),
    );
  }

  Widget _stack(Animation<double> fade, bool body, Station? station) {
    final hasScrubber = model.isPlaylist;
    return Stack(
      clipBehavior: Clip.none,
      children: [
        TvBrandInCorner(opacity: fade),
        Positioned(
          top: TvLook.topBarTop,
          right: TvLook.margin,
          child: _Recede(fade: fade, child: _Corner(pane: this)),
        ),
        if (body) ...[
          Positioned(
            top: contentTop,
            left: leading,
            child: _Recede(fade: fade, child: _Artwork(model: model)),
          ),
          AnimatedPositioned(
            duration: _roomChange,
            curve: Curves.easeInOut,
            top: linesTop(hasScrubber: hasScrubber),
            left: textLeading,
            width: linesWidth,
            child: _Recede(
                fade: fade, child: _Info(pane: this, station: station!)),
          ),
          if (hasScrubber)
            Positioned(
              top: scrubberTop,
              left: textLeading,
              width: linesWidth,
              child: _Recede(
                fade: fade,
                child: TvPlaylistScrubber(
                  focusNode: focus.scrubber,
                  onArrow: (to) => actions.onArrow(TvSpot.scrubber, 0, to),
                  onPress: model.togglePlayback,
                ),
              ),
            ),
          AnimatedPositioned(
            duration: _roomChange,
            curve: Curves.easeInOut,
            top: buttonsTop(hasScrubber: hasScrubber),
            left: textLeading,
            child: _Recede(fade: fade, child: _Buttons(pane: this)),
          ),
        ],
      ],
    );
  }
}

/// A part of the player that fades as the rows scroll over it: each part
/// fades on its own, small layers rather than one the size of the player
/// (Apple TV draws it as one layer; a large live layer costs too much on
/// a TV's GPU).
class _Recede extends StatelessWidget {
  const _Recede({required this.fade, required this.child});

  final Animation<double> fade;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    return FadeTransition(opacity: fade, child: child);
  }
}

/// The top right corner, left to right: the recent songs (a playlist's
/// items), favorite, share, the screensaver and Settings, at the buttons'
/// usual spacing; the selected one's name shows under it.
class _Corner extends StatelessWidget {
  const _Corner({required this.pane});

  final TvPlayerPane pane;

  @override
  Widget build(BuildContext context) {
    final model = pane.model;
    final actions = pane.actions;
    final isPlaylist = model.isPlaylist;
    final nightOn = pane.sleepTimerRuns;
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
      spacing: TvLook.buttonGap,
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
              'Ecran de redare', actions.onRestNow),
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

/// A corner button; its name shows under it only while it is selected,
/// hanging below without widening it, so the buttons keep their spacing.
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

  /// Room on each side for a name wider than its button.
  static const _nameOverhang = 60.0;

  @override
  Widget build(BuildContext context) {
    final node = pane.focus.corner[index];
    const side = TvLook.cornerButtonSide;
    return Stack(
      clipBehavior: Clip.none,
      children: [
        TvCircleButton(
          icon: icon,
          label: name,
          size: side,
          tint: tint,
          focusNode: node,
          onArrow: (to) => pane.actions.onArrow(TvSpot.corner, index, to),
          onPressed: onPressed,
        ),
        Positioned(
          top: side + 9,
          left: -_nameOverhang,
          right: -_nameOverhang,
          child: IgnorePointer(
            child: ExcludeSemantics(
              child: ListenableBuilder(
                listenable: node,
                builder: (context, _) => AnimatedOpacity(
                  opacity: node.hasFocus ? 1 : 0,
                  duration: TvLook.focusChange,
                  child: Text(
                    name,
                    maxLines: 1,
                    textAlign: TextAlign.center,
                    style: const TextStyle(
                      color: Colors.white,
                      fontSize: 10,
                      fontWeight: FontWeight.w600,
                      shadows: [
                        Shadow(color: Color(0x99000000), blurRadius: 6),
                      ],
                    ),
                  ),
                ),
              ),
            ),
          ),
        ),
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
              shadows: heroTextShadow,
            ),
          ),
        ),
        const SizedBox(height: 3),
        if (station.isPlaylist)
          _PlaylistLine(
            text: subtitle,
            focusNode: pane.focus.playlistLine,
            onSelect: pane.actions.onList,
            onArrow: (to) => pane.actions.onArrow(TvSpot.playlistLine, 0, to),
          )
        else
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
                  color: TvColors.textSecondary,
                  fontSize: 15.5,
                  shadows: heroTextShadow,
                ),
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

/// A playlist's line under the title, "Listă de redare · 3 piese ›", which
/// opens its items to play another one, as Apple TV's `HeroLineButton`:
/// at rest the line itself; in focus black on a white capsule, a little
/// larger from its leading edge. The text keeps its place, in line with
/// the lines over it; the capsule reaches out around it.
class _PlaylistLine extends StatelessWidget {
  const _PlaylistLine({
    required this.text,
    required this.focusNode,
    required this.onSelect,
    required this.onArrow,
  });

  final String text;
  final FocusNode focusNode;
  final VoidCallback onSelect;
  final KeyEventResult Function(TraversalDirection to) onArrow;

  /// Around the text in the capsule.
  static const _inset = 9.0;
  static const _change = Duration(milliseconds: 200);

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      height: 20,
      child: TvFocusable(
        focusNode: focusNode,
        onSelect: onSelect,
        onArrow: onArrow,
        semanticLabel: '$text, deschide lista de redare',
        builder: (context, focused, _) => Align(
          alignment: Alignment.centerLeft,
          child: AnimatedScale(
            scale: focused ? 1.06 : 1,
            duration: _change,
            curve: Curves.easeInOut,
            alignment: Alignment.centerLeft,
            child: Stack(
              clipBehavior: Clip.none,
              children: [
                Positioned(
                  left: -_inset,
                  right: -_inset,
                  top: -4,
                  bottom: -4,
                  child: AnimatedContainer(
                    duration: _change,
                    decoration: BoxDecoration(
                      color: focused ? Colors.white : const Color(0x00FFFFFF),
                      borderRadius: BorderRadius.circular(14),
                      boxShadow: [
                        if (focused)
                          const BoxShadow(
                            color: Color(0x59000000),
                            blurRadius: 16,
                            offset: Offset(0, 8),
                          ),
                      ],
                    ),
                  ),
                ),
                _label(focused),
              ],
            ),
          ),
        ),
      ),
    );
  }

  Widget _label(bool focused) {
    final color = focused ? Colors.black : TvColors.textSecondary;
    return AnimatedDefaultTextStyle(
      duration: _change,
      style: TextStyle(
        color: color,
        fontSize: 15.5,
        shadows: focused ? const [] : heroTextShadow,
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Flexible(
            child: Text(text, maxLines: 1, overflow: TextOverflow.ellipsis),
          ),
          const SizedBox(width: 4),
          Icon(Icons.chevron_right_rounded, size: 16, color: color),
        ],
      ),
    );
  }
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
    shadows: heroTextShadow,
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
