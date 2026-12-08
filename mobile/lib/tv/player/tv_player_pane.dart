import 'package:extended_image/extended_image.dart';
import 'package:flutter/material.dart';

import '../../types/Station.dart';
import '../ambient/tv_ambient_settings.dart';
import '../ambient/tv_fireplace.dart';
import '../ambient/tv_fireplace_views.dart';
import '../home/tv_home_text.dart';
import '../tv_playback_steps.dart';
import '../tv_theme.dart';
import '../widgets/tv_circle_button.dart';
import '../widgets/tv_corner_button.dart';
import '../widgets/tv_focusable.dart';
import '../widgets/tv_marquee_text.dart';
import 'tv_player_model.dart';
import 'tv_playlist_scrubber.dart';

/// The player's words stay readable over a bright picture or video.
const heroTextShadow = [
  Shadow(color: Color(0x99000000), blurRadius: 10, offset: Offset(0, 1)),
];

/// Where a focusable of the player stands.
enum TvSpot { control, corner, scrubber, playlistLine, back }

/// The player's focus: its buttons, a playlist item's progress bar over
/// them, the playlist's line over that, and its corner.
class TvPlayerFocus {
  final controls = List.generate(7, (i) => FocusNode(debugLabel: 'control-$i'),
      growable: false);
  final corner = List.generate(7, (i) => FocusNode(debugLabel: 'corner-$i'),
      growable: false);
  final scrubber = FocusNode(debugLabel: 'scrubber');
  final playlistLine = FocusNode(debugLabel: 'playlist-line');

  /// "Toate posturile", first in the corner: back to the list.
  final back = FocusNode(debugLabel: 'back-to-list');

  /// The player button last in focus: Up from the rows comes back to it.
  int lastControl = 1;

  static const previous = 0;
  static const play = 1;
  static const next = 2;
  static const like = 3;
  static const dislike = 4;
  static const lyrics = 5;
  static const subtitles = 6;

  static const list = 0;
  static const favorite = 1;
  static const share = 2;
  static const rest = 3;

  /// Shown once Settings' "Șemineu" is on.
  static const fireplace = 4;
  static const sleep = 5;
  static const settings = 6;

  /// The corner's buttons on screen now, left to right.
  static List<int> cornerShown(
          {required bool hasStation, required bool hasFireplace}) =>
      [
        if (hasStation) ...[list, favorite, share, rest],
        if (hasFireplace) fireplace,
        sleep,
        settings,
      ];

  void dispose() {
    for (final node in [
      ...controls,
      ...corner,
      scrubber,
      playlistLine,
      back,
    ]) {
      node.dispose();
    }
  }
}

/// What the player's controls ask for.
class TvPlayerActions {
  const TvPlayerActions({
    required this.onArrow,
    required this.onList,
    required this.onSubtitles,
    required this.onShare,
    required this.onRestNow,
    required this.onBack,
    required this.onSleep,
    required this.onSettings,
  });

  final KeyEventResult Function(TvSpot spot, int index, TraversalDirection to)
      onArrow;
  final VoidCallback onList;

  /// The video's subtitles, to choose.
  final VoidCallback onSubtitles;
  final VoidCallback onShare;
  final VoidCallback onRestNow;

  /// Back to the list, as the remote's Back.
  final VoidCallback onBack;
  final VoidCallback onSleep;
  final VoidCallback onSettings;
}

/// The station page of the Android TV app, full screen, as Apple TV's: top
/// right "Toate posturile", then the recent songs, favorite, share,
/// screensaver, the sleep timer and Settings, each named under it (the
/// brand stays top left, drawn by the screen under both the list and the
/// page); in the middle the artwork, the station line (name, listeners,
/// rating), one title line that slides when long, the artist, and one line
/// of buttons (previous, play, next, then like, dislike and the song's
/// lyrics).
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
    required this.sleepName,
    this.showsBody = true,
    this.shown = kAlwaysCompleteAnimation,
  });

  final TvPlayerModel model;

  /// How far the page shows, 0 to 1, as it opens over the list or closes:
  /// each part fades on its own (small layers), never the page as one.
  final Animation<double> shown;

  /// False while a YouTube clip's "up next" card stands in for the
  /// player's lines.
  final bool showsBody;
  final TvPlayerFocus focus;
  final TvPlayerActions actions;

  /// The sleep timer runs: its button is pink.
  final bool sleepTimerRuns;

  /// The sleep timer's name: "Somn", and when it ends while it runs.
  final String sleepName;

  // Apple TV's `HomeLayout`, halved (1920×1080 points, 960×540 dp).

  /// The page's height: the screen.
  static const height = 540.0;

  /// From the top to the artwork: in the middle of the room between the
  /// corner buttons' bottom and the screen's lower edge (the user: "the
  /// thumbnail and all the things should be aligned in the center of the
  /// available space").
  static const contentTop = (_cornerBottom + height) / 2 - artworkSide / 2;
  static const _cornerBottom = TvLook.topBarTop + TvLook.cornerButtonSide;
  static const artworkSide = 220.0;
  static const gap = 36.0;

  /// The lines: a long title slides within them (Apple TV's 820 points,
  /// halved).
  static const linesWidth = 410.0;

  /// The artwork, the lines and the buttons stand as one group in the
  /// middle of the screen's width.
  static const leading = (960 - artworkSide - gap - linesWidth) / 2;
  static const textLeading = leading + artworkSide + gap;

  /// The lines' height: the station's line (16) and its gap (4), the
  /// title (a 28 dp line), its gap (3) and the artist's line (20).
  static const linesHeight = 16 + 4 + 33 + 3 + 20;

  // The lines and the buttons, one group in the middle of the artwork's
  // height, as Apple TV's, with the room of a playlist item's progress bar
  // between them for every station: from one station to the next nothing
  // moves (the user: "when i press next, there is no layout shift keep the
  // station name, listeners, song title and so on the same"). A radio
  // leaves that room empty. The golden ratio's spacing around each piece.
  static const _goldenRatio = 1.618;

  /// The progress bar's height: its dot's box (16), a gap (1) and the
  /// times under it (13).
  static const scrubberHeight = 16.0 + 1 + 13;
  static const _groupRoom =
      artworkSide - linesHeight - scrubberHeight - TvLook.pagePlaySide;

  /// From the artwork's top to the station's line.
  static final linesInset =
      (_groupRoom / (2 + 2 / _goldenRatio)).roundToDouble();
  static final _groupGap = (linesInset / _goldenRatio).roundToDouble();

  /// From the top of the pane to the station's line.
  static final linesTop = contentTop + linesInset;

  /// From the top of the pane to a playlist item's progress bar.
  static final scrubberTop = linesTop + linesHeight + _groupGap;

  /// From the top of the pane to the buttons.
  static final buttonsTop = scrubberTop + scrubberHeight + _groupGap;

  @override
  Widget build(BuildContext context) {
    final station = model.station;
    final body = station != null && showsBody;
    return _stack(shown, body, station);
  }

  Widget _stack(Animation<double> fade, bool body, Station? station) {
    final hasScrubber = model.isPlaylist;
    return Stack(
      clipBehavior: Clip.none,
      children: [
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
          Positioned(
            top: linesTop,
            left: textLeading,
            width: linesWidth,
            child: _Recede(
              fade: fade,
              // Another station's lines replace the last one's at once, in
              // the same places: a fade of one over the other read as a
              // slow, shifting change. Its own songs still fade from one
              // to the next.
              child: KeyedSubtree(
                key: ValueKey(station!.id),
                child: _Info(pane: this, station: station),
              ),
            ),
          ),
          // Keyed: whatever comes in or goes over them, the buttons keep
          // their element, and play its focus.
          if (hasScrubber)
            Positioned(
              key: const ValueKey('scrubber'),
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
          Positioned(
            key: const ValueKey('buttons'),
            top: buttonsTop,
            left: textLeading,
            child: _Recede(fade: fade, child: _Buttons(pane: this)),
          ),
        ],
      ],
    );
  }
}

/// A part of the station page that fades as the page opens or closes:
/// each part fades on its own, small layers rather than one the size of
/// the screen (Apple TV draws it as one layer; a large live layer costs
/// too much on a TV's GPU).
class _Recede extends StatelessWidget {
  const _Recede({required this.fade, required this.child});

  final Animation<double> fade;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    return FadeTransition(opacity: fade, child: child);
  }
}

/// The top right corner, left to right: "Toate posturile", the recent
/// songs (a playlist's items), favorite, share, the screensaver, the sleep
/// timer and Settings, at the buttons' usual spacing; the selected one's
/// name shows under it.
class _Corner extends StatelessWidget {
  const _Corner({required this.pane});

  final TvPlayerPane pane;

  @override
  Widget build(BuildContext context) {
    final model = pane.model;
    final actions = pane.actions;
    final isPlaylist = model.isPlaylist;
    final sleepOn = pane.sleepTimerRuns;
    Widget slot(int i, IconData icon, String name, VoidCallback onPressed,
            {Color? tint}) =>
        TvCornerButton(
          // Keyed: the four slots that come with a station go in before
          // the sleep timer and Settings, which must keep their own
          // buttons (and their focus look).
          key: ValueKey(i),
          focusNode: pane.focus.corner[i],
          icon: icon,
          name: name,
          tint: tint,
          onPressed: onPressed,
          onArrow: (to) => actions.onArrow(TvSpot.corner, i, to),
        );
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      spacing: TvLook.buttonGap,
      children: [
        // Back to the list, as the remote's Back, its name alone (the
        // user: "toate posturile shouldn't have any icon and move it to
        // the right group of icons"). Up from the page lands on it.
        TvCapsuleButton(
          key: const ValueKey('all-stations'),
          title: 'Toate posturile',
          height: TvLook.cornerButtonSide,
          fontSize: 12,
          focusNode: pane.focus.back,
          onPressed: actions.onBack,
          onArrow: (to) => actions.onArrow(TvSpot.back, 0, to),
        ),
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
              'Ascunde butoanele', actions.onRestNow),
        ],
        // Lights the fire or puts it out, pink while it burns.
        if (TvFireplace.instance.showsButton)
          TvFireplaceButton(
            key: const ValueKey(TvPlayerFocus.fireplace),
            focusNode: pane.focus.corner[TvPlayerFocus.fireplace],
            onArrow: (to) =>
                actions.onArrow(TvSpot.corner, TvPlayerFocus.fireplace, to),
          ),
        // Its own button, pink while it runs (the user: "move somn button
        // to be a native button and the settings will open directly all
        // settings").
        slot(
          TvPlayerFocus.sleep,
          sleepOn ? Icons.bedtime_rounded : Icons.bedtime_outlined,
          pane.sleepName,
          actions.onSleep,
          tint: sleepOn ? TvColors.primary : null,
        ),
        slot(TvPlayerFocus.settings, Icons.settings_outlined, 'Setări',
            actions.onSettings),
      ],
    );
  }
}

/// The playing item's picture, else the station's; the next and previous
/// stations' load ahead, unseen, so either shows at once (the user:
/// "optimize to have low latency, make sure that you display it very
/// fast").
class _Artwork extends StatelessWidget {
  const _Artwork({required this.model});

  final TvPlayerModel model;

  static const _pixels = 400;

  @override
  Widget build(BuildContext context) {
    return Stack(
      clipBehavior: Clip.none,
      children: [
        for (final station in model.neighbours)
          Positioned(
            key: ValueKey('ahead-${station.id}'),
            left: 0,
            top: 0,
            width: 1,
            height: 1,
            child: Opacity(opacity: 0, child: _picture(station)),
          ),
        _frame(),
      ],
    );
  }

  static Widget _picture(Station station) =>
      station.displayThumbnail(cacheWidth: _pixels, sourceWidth: _pixels);

  Widget _frame() {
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
                cacheWidth: _pixels,
                fit: BoxFit.cover)
            : KeyedSubtree(
                key: ValueKey('station-${station.id}'),
                child: _picture(station),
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
    // Apple TV's `HomeHeroText.title` and `subtitle`; a radio without a
    // song names itself on the song's line ([TvHomeText.song]).
    final song = TvHomeText.song(station);
    final title = item?.title ?? (isRadio ? song.title : station.title);
    final subtitle = isRadio ? song.artist : TvHomeText.cardSubtitle(station);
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

/// A media button with its name centred under it while it is selected
/// (the user: "display also the label for the selected media control
/// buttons"), on one line under the row whatever the button's size.
class _Named extends StatelessWidget {
  const _Named(this.button);

  final TvCircleButton button;

  @override
  Widget build(BuildContext context) {
    return TvNameUnder(
      focusNode: button.focusNode!,
      name: button.label,
      height: TvLook.pagePlaySide,
      child: SizedBox(
        height: TvLook.pagePlaySide,
        child: Center(child: button),
      ),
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
      height: TvLook.pagePlaySide,
      child: Row(
        children: [
          _Named(TvCircleButton(
            icon: Icons.fast_rewind_rounded,
            label: model.isPlaylist ? 'Anterior' : 'Postul anterior',
            size: TvLook.pageButtonSide,
            focusNode: focus.controls[TvPlayerFocus.previous],
            onArrow: from(TvPlayerFocus.previous),
            onPressed: TvPlaybackSteps.previous,
          )),
          const SizedBox(width: TvLook.buttonGap),
          _Named(TvCircleButton(
            icon: model.showsPause
                ? Icons.pause_rounded
                : Icons.play_arrow_rounded,
            label: model.showsPause ? 'Pauză' : 'Redă',
            size: TvLook.pagePlaySide,
            isPrimary: true,
            isLoading: model.isConnecting,
            focusNode: focus.controls[TvPlayerFocus.play],
            onArrow: from(TvPlayerFocus.play),
            onPressed: model.togglePlayback,
          )),
          const SizedBox(width: TvLook.buttonGap),
          _Named(TvCircleButton(
            icon: Icons.fast_forward_rounded,
            label: model.isPlaylist ? 'Următorul' : 'Postul următor',
            size: TvLook.pageButtonSide,
            focusNode: focus.controls[TvPlayerFocus.next],
            onArrow: from(TvPlayerFocus.next),
            onPressed: TvPlaybackSteps.next,
          )),
          if (canRate) ...[
            const SizedBox(width: TvLook.playerGroupGap),
            _Named(TvCircleButton(
              icon: model.like == 1
                  ? Icons.thumb_up_rounded
                  : Icons.thumb_up_outlined,
              label: 'Apreciază',
              size: TvLook.pageSmallSide,
              tint: model.like == 1 ? TvColors.primary : null,
              focusNode: focus.controls[TvPlayerFocus.like],
              onArrow: from(TvPlayerFocus.like),
              onPressed: model.toggleLike,
            )),
            const SizedBox(width: TvLook.buttonGap),
            _Named(TvCircleButton(
              icon: model.like == -1
                  ? Icons.thumb_down_rounded
                  : Icons.thumb_down_outlined,
              label: 'Nu îmi place',
              size: TvLook.pageSmallSide,
              tint: model.like == -1 ? TvColors.primary : null,
              focusNode: focus.controls[TvPlayerFocus.dislike],
              onArrow: from(TvPlayerFocus.dislike),
              onPressed: model.toggleDislike,
            )),
            const SizedBox(width: TvLook.buttonGap),
            _LyricsButton(
              shows: model.hasLyrics,
              focusNode: focus.controls[TvPlayerFocus.lyrics],
              onArrow: from(TvPlayerFocus.lyrics),
            ),
          ],
          // A video with subtitles: their choice, pink while they show.
          if (model.hasSubtitles) ...[
            const SizedBox(width: TvLook.playerGroupGap),
            _Named(TvCircleButton(
              icon: model.showsSubtitles
                  ? Icons.closed_caption_rounded
                  : Icons.closed_caption_off_outlined,
              label: 'Subtitrări',
              size: TvLook.pageSmallSide,
              tint: model.showsSubtitles ? TvColors.primary : null,
              focusNode: focus.controls[TvPlayerFocus.subtitles],
              onArrow: from(TvPlayerFocus.subtitles),
              onPressed: actions.onSubtitles,
            )),
          ],
        ],
      ),
    );
  }
}

/// Turns the heard song's words on the playing screen on and off, as
/// Apple TV's `LyricsButton`: the same value as Settings' "Versuri pe
/// ecranul de redare" ([TvAmbientSettings.showsRestingLyrics]). On, its
/// icon is filled pink and its name says it hides them; off, an outline
/// that shows them. It keeps its place when the song has none, empty and
/// out of the focus's reach, so nothing beside it moves from song to song.
class _LyricsButton extends StatelessWidget {
  const _LyricsButton({
    required this.shows,
    required this.focusNode,
    required this.onArrow,
  });

  final bool shows;
  final FocusNode focusNode;
  final KeyEventResult Function(TraversalDirection) onArrow;

  /// The name under it in focus: what a press does.
  static String name({required bool isOn}) =>
      isOn ? 'Ascunde versurile' : 'Arată versurile';

  @override
  Widget build(BuildContext context) {
    final settings = TvAmbientSettings.instance;
    return ExcludeFocus(
      excluding: !shows,
      child: ExcludeSemantics(
        excluding: !shows,
        child: AnimatedOpacity(
          opacity: shows ? 1 : 0,
          duration: TvLook.contentChange,
          curve: Curves.easeInOut,
          child: ListenableBuilder(
            listenable: settings,
            builder: (context, _) {
              final isOn = settings.showsRestingLyrics;
              return _Named(TvCircleButton(
                icon: isOn ? Icons.lyrics_rounded : Icons.lyrics_outlined,
                label: name(isOn: isOn),
                size: TvLook.pageSmallSide,
                tint: isOn ? TvColors.primary : null,
                focusNode: focusNode,
                onArrow: onArrow,
                onPressed: () => settings.setShowsRestingLyrics(!isOn),
              ));
            },
          ),
        ),
      ),
    );
  }
}
