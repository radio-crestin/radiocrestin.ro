import 'package:extended_image/extended_image.dart';
import 'package:flutter/material.dart';

import '../../types/Station.dart';
import '../player/tv_player_model.dart';
import '../tv_theme.dart';
import '../widgets/tv_focusable.dart';
import '../widgets/tv_marquee_text.dart';
import '../widgets/tv_playing_bars.dart';

/// What plays, first on the list, over its rows (the user: "integrate
/// what's playing now above for you, aligned to left and that's easy to
/// focus and tap on it.. and also display its metadata and so on
/// nicely"): the song's picture, "Se aude acum", the song, its artist and
/// the station. A press opens the station's page, play in focus.
///
/// At rest a translucent platter; in focus it lightens and lifts, as a
/// card does. Apple TV's `NowPlayingRow`, its sizes halved; its picture
/// stands in line with the rows' cards, the platter reaching out around it.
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

  static const artworkSide = 66.0;

  /// Around the picture and the lines, inside the platter.
  static const inset = 9.0;
  static const _textWidth = 380.0;
  static const _radius = 12.0;

  /// The room it takes over the rows, the gap under it included.
  static const room = artworkSide + 2 * inset + 20;

  static const _restFill = Color(0x331C1C1E);
  static const _restEdge = Color(0x1FFFFFFF);
  static const _focusedFill = Color(0x40FFFFFF);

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
        alignment: Alignment.centerLeft,
        duration: TvLook.focusChange,
        curve: Curves.easeOut,
        child: AnimatedContainer(
          duration: TvLook.focusChange,
          curve: Curves.easeOut,
          padding: const EdgeInsets.all(inset),
          decoration: BoxDecoration(
            color: focused ? _focusedFill : _restFill,
            borderRadius: BorderRadius.circular(_radius),
            border: Border.all(
                color: focused ? Colors.transparent : _restEdge),
            boxShadow: focused
                ? const [
                    BoxShadow(
                      color: Color(0x80000000),
                      blurRadius: 18,
                      offset: Offset(0, 10),
                    ),
                  ]
                : null,
          ),
          child: ExcludeSemantics(
            child: Row(
              mainAxisSize: MainAxisSize.min,
              spacing: 14,
              children: [
                _Artwork(model: model, station: station),
                SizedBox(
                  width: _textWidth,
                  child: AnimatedSwitcher(
                    duration: const Duration(milliseconds: 400),
                    layoutBuilder: _leftAligned,
                    child: _Lines(
                      key: ValueKey(title + artist),
                      model: model,
                      station: station,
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

  static Widget _leftAligned(Widget? current, List<Widget> previous) =>
      Stack(
        alignment: Alignment.centerLeft,
        children: [...previous, if (current != null) current],
      );
}

/// What the now-playing item says, as Apple TV's `NowPlayingLines`: the
/// song (a playlist's item), else the station's name; and the song's
/// artist.
abstract final class TvNowPlayingLines {
  static String title(Station station, TvPlayerModel model) {
    final item = station.isPlaylist ? model.playlistItem : null;
    if (item != null) return item.title;
    final String song = station.songTitle;
    return song.isEmpty ? station.title : song;
  }

  static String artist(Station station) =>
      station.isPlaylist ? '' : station.songArtist;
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
        borderRadius: BorderRadius.circular(7),
      ),
      clipBehavior: Clip.antiAlias,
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
    );
  }
}

/// "SE AUDE ACUM" (or "ÎN PAUZĂ"), the song, its artist, the station.
class _Lines extends StatelessWidget {
  const _Lines({
    super.key,
    required this.model,
    required this.station,
    required this.title,
    required this.artist,
  });

  final TvPlayerModel model;
  final Station station;
  final String title;
  final String artist;

  @override
  Widget build(BuildContext context) {
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.start,
      spacing: 3,
      children: [
        _Status(isPlaying: model.showsPause),
        TvMarqueeText(
          title,
          style: const TextStyle(
            color: Colors.white,
            fontSize: 17,
            fontWeight: FontWeight.w900,
          ),
        ),
        if (artist.isNotEmpty)
          Text(
            artist,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: const TextStyle(color: TvColors.textSecondary, fontSize: 12),
          ),
        _StationLine(station: station),
      ],
    );
  }
}

class _Status extends StatelessWidget {
  const _Status({required this.isPlaying});

  final bool isPlaying;

  @override
  Widget build(BuildContext context) {
    return Row(
      spacing: 5,
      children: [
        TvPlayingBars(
            isPlaying: isPlaying, height: 8, color: TvLook.primaryBright),
        Text(
          isPlaying ? 'SE AUDE ACUM' : 'ÎN PAUZĂ',
          style: const TextStyle(
            color: TvLook.primaryBright,
            fontSize: 8.5,
            fontWeight: FontWeight.w700,
            letterSpacing: 1,
          ),
        ),
      ],
    );
  }
}

/// "RVE SUCEAVA  🎧 73", as Apple TV's `StationInfoLine` without stars.
class _StationLine extends StatelessWidget {
  const _StationLine({required this.station});

  final Station station;

  static const _size = 8.5;

  @override
  Widget build(BuildContext context) {
    final listeners = (station.totalListeners as int?) ?? 0;
    return Row(
      spacing: 8,
      children: [
        Flexible(
          child: Text(
            (station.title as String).toUpperCase(),
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: const TextStyle(
              color: TvColors.textSecondary,
              fontSize: _size - 0.5,
              fontWeight: FontWeight.w700,
              letterSpacing: 1,
            ),
          ),
        ),
        if (listeners > 0)
          Row(
            mainAxisSize: MainAxisSize.min,
            spacing: 3,
            children: [
              const Icon(Icons.headphones_rounded,
                  size: _size, color: TvColors.textSecondary),
              Text(
                '$listeners',
                style: const TextStyle(
                  color: TvColors.textSecondary,
                  fontSize: _size,
                  fontFeatures: [FontFeature.tabularFigures()],
                ),
              ),
            ],
          ),
      ],
    );
  }
}
