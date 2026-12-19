import 'package:extended_image/extended_image.dart';
import 'package:flutter/material.dart';

import '../../types/Station.dart';
import '../player/tv_player_model.dart';
import 'tv_home_text.dart';
import '../tv_theme.dart';
import '../widgets/tv_focusable.dart';
import '../widgets/tv_marquee_text.dart';
import '../widgets/tv_playing_bars.dart';

/// What plays, first on the list, over its rows (the user: "integrate
/// what's playing now above for you, aligned to left and that's easy to
/// focus and tap on it", "make the current playing station on homepage
/// look better and more native"): a card with the song's picture, "Se
/// aude acum" and the station, the song, and its artist, each on its own
/// line, which keeps its place when a song starts or ends ([TvHomeText.song]).
/// A press opens the station's page, play in focus.
///
/// Apple TV's `NowPlayingRow` (tvOS's own frosted card), its sizes halved.
/// A dark see-through fill stands in for its frosted glass: a live blur
/// costs too much on a TV's GPU, and the words must read over any picture
/// behind the list. In focus it lifts and brightens, as a card does. Its
/// left edge is the cards' left edge.
class TvNowPlayingItem extends StatelessWidget {
  const TvNowPlayingItem({
    super.key,
    required this.model,
    required this.focusNode,
    required this.onPressed,
    required this.onArrow,
  });

  final TvPlayerModel model;
  final FocusNode focusNode;
  final VoidCallback onPressed;
  final KeyEventResult Function(TraversalDirection to) onArrow;

  static const artworkSide = 60.0;

  /// Around the picture and the lines, inside the card.
  static const inset = 8.0;
  static const width = 390.0;
  static const height = artworkSide + 2 * inset;

  /// The room it takes over the rows, the gap under it included.
  static const room = height + 18;

  static const _radius = 12.0;
  static const _restFill = Color(0x66000000);
  static const _focusedFill = Color(0x8C3A3A3C);
  static const _restEdge = Color(0x14FFFFFF);
  static const _focusedEdge = Color(0x29FFFFFF);

  @override
  Widget build(BuildContext context) {
    final station = model.station!;
    final title = TvNowPlayingLines.title(station, model);
    final artist = TvNowPlayingLines.artist(station);
    final song = artist.isEmpty ? title : '$title, $artist';
    return TvFocusable(
      focusNode: focusNode,
      onSelect: onPressed,
      onArrow: onArrow,
      semanticLabel: 'Se aude acum: $song, pe ${station.title}',
      builder: (context, focused, _) => AnimatedScale(
        scale: focused ? 1.05 : 1,
        duration: TvLook.focusChange,
        curve: Curves.easeOut,
        child: AnimatedContainer(
          duration: TvLook.focusChange,
          curve: Curves.easeOut,
          width: width,
          height: height,
          padding: const EdgeInsets.all(inset),
          decoration: BoxDecoration(
            color: focused ? _focusedFill : _restFill,
            borderRadius: BorderRadius.circular(_radius),
            border: Border.all(color: focused ? _focusedEdge : _restEdge),
            boxShadow: focused
                ? const [
                    BoxShadow(
                      color: Color(0x80000000),
                      blurRadius: 20,
                      offset: Offset(0, 10),
                    ),
                  ]
                : null,
          ),
          child: ExcludeSemantics(
            child: Row(
              spacing: 12,
              children: [
                _Artwork(model: model, station: station),
                Expanded(
                  child: AnimatedSwitcher(
                    duration: const Duration(milliseconds: 400),
                    layoutBuilder: _leftAligned,
                    child: _Lines(
                      key: ValueKey(title + artist),
                      isPlaying: model.showsPause,
                      station: station.title as String,
                      title: title,
                      artist: artist,
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  static Widget _leftAligned(Widget? current, List<Widget> previous) => Stack(
        alignment: Alignment.centerLeft,
        children: [...previous, if (current != null) current],
      );
}

/// What the now-playing item says, as Apple TV's `NowPlayingLines`: the
/// song (a playlist's item), else the station's name; and the song's
/// artist ([TvHomeText.song]).
abstract final class TvNowPlayingLines {
  static String title(Station station, TvPlayerModel model) {
    final item = station.isPlaylist ? model.playlistItem : null;
    return item?.title ?? TvHomeText.song(station).title;
  }

  static String artist(Station station) =>
      station.isPlaylist ? '' : TvHomeText.song(station).artist;
}

/// The playing item's picture, else the song's, else the station's logo.
class _Artwork extends StatelessWidget {
  const _Artwork({required this.model, required this.station});

  final TvPlayerModel model;
  final Station station;

  @override
  Widget build(BuildContext context) {
    final thumb = station.isPlaylist ? model.playlistItem?.thumbnailUrl : null;
    return Container(
      width: TvNowPlayingItem.artworkSide,
      height: TvNowPlayingItem.artworkSide,
      decoration: BoxDecoration(
        color: TvColors.surfaceVariant,
        borderRadius: BorderRadius.circular(6),
        boxShadow: const [
          BoxShadow(
              color: Color(0x59000000), blurRadius: 10, offset: Offset(0, 4)),
        ],
      ),
      child: ClipRRect(
        borderRadius: BorderRadius.circular(6),
        child: AnimatedSwitcher(
          duration: TvLook.contentChange,
          child: thumb != null && thumb.isNotEmpty
              ? ExtendedImage.network(thumb,
                  key: ValueKey(thumb),
                  cache: true,
                  cacheWidth: 256,
                  fit: BoxFit.cover)
              : KeyedSubtree(
                  key: ValueKey('station-${station.id}'),
                  // The cards' size: the picture comes from memory.
                  child: station.displayThumbnail(cacheWidth: 256),
                ),
        ),
      ),
    );
  }
}

/// "Se aude acum · station" (or "În pauză · station"), the song, then the
/// artist: three lines of fixed heights, the artist's kept empty without
/// one.
class _Lines extends StatelessWidget {
  const _Lines({
    super.key,
    required this.isPlaying,
    required this.station,
    required this.title,
    required this.artist,
  });

  final bool isPlaying;
  final String station;
  final String title;
  final String artist;

  static const _soft = Color(0xBFFFFFFF);

  @override
  Widget build(BuildContext context) {
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.start,
      spacing: 2,
      children: [
        SizedBox(
          height: 12,
          child: Row(
            spacing: 4,
            children: [
              TvPlayingBars(isPlaying: isPlaying, height: 7),
              Flexible(
                child: Text(
                  '${isPlaying ? 'Se aude acum' : 'În pauză'} · $station',
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                    color: _soft,
                    fontSize: 9,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ),
            ],
          ),
        ),
        SizedBox(
          height: 20,
          child: TvMarqueeText(
            title,
            style: const TextStyle(
              color: Colors.white,
              fontSize: 15,
              fontWeight: FontWeight.w700,
            ),
          ),
        ),
        SizedBox(
          height: 15,
          child: Text(
            artist,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: const TextStyle(color: _soft, fontSize: 11),
          ),
        ),
      ],
    );
  }
}
