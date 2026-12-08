import 'package:extended_image/extended_image.dart';
import 'package:flutter/material.dart';

import '../../types/Station.dart';
import '../player/tv_player_model.dart';
import '../tv_theme.dart';
import '../widgets/tv_focusable.dart';
import '../widgets/tv_playing_bars.dart';
import 'tv_home_text.dart';

/// What plays, as the list's first item, over its rows and in line with
/// them: the artwork, then "SE AUDE ACUM", the song, its artist and the
/// station. A press opens the station's page (the user: "integrate what's
/// playing now above For you, aligned to left and that's easy to focus and
/// tap on it").
///
/// At rest a dark translucent panel; in focus it lightens and lifts, as a
/// card does. Shown only while a station is current.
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

  static const artworkSide = 96.0;
  static const _inset = 10.0;
  static const _linesWidth = 360.0;
  static const _radius = 14.0;

  /// The panel's height, at rest.
  static const height = artworkSide + 2 * _inset;

  /// The room it takes in the list: the panel, and under it the room its
  /// lift and the first row's title need.
  static const room = height + 20;

  static const _restFill = Color(0x661C1C1E);
  static const _restEdge = Color(0x26FFFFFF);
  static const _focusedFill = Color(0x40FFFFFF);

  @override
  Widget build(BuildContext context) {
    final station = model.station!;
    return TvFocusable(
      focusNode: focusNode,
      onSelect: onPressed,
      onArrow: onArrow,
      semanticLabel: 'Se aude acum: ${station.title}',
      builder: (context, focused, _) => AnimatedScale(
        scale: focused ? 1.04 : 1,
        alignment: Alignment.centerLeft,
        duration: TvLook.focusChange,
        curve: Curves.easeOut,
        child: AnimatedContainer(
          duration: TvLook.focusChange,
          curve: Curves.easeOut,
          height: height,
          padding: const EdgeInsets.fromLTRB(_inset, _inset, 18, _inset),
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
              spacing: 16,
              children: [
                _Artwork(model: model, station: station),
                SizedBox(
                  width: _linesWidth,
                  child: _Lines(model: model, station: station),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// The song's cover when it has one (a playlist item's picture), else
/// the station's logo, as on the station page.
class _Artwork extends StatelessWidget {
  const _Artwork({required this.model, required this.station});

  final TvPlayerModel model;
  final Station station;

  @override
  Widget build(BuildContext context) {
    final thumb = model.isPlaylist ? model.playlistItem?.thumbnailUrl : null;
    return Container(
      width: TvNowPlayingItem.artworkSide,
      height: TvNowPlayingItem.artworkSide,
      decoration: BoxDecoration(
        color: TvColors.surfaceVariant,
        borderRadius: BorderRadius.circular(TvLook.tileRadius),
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

/// "SE AUDE ACUM", the song (or the station's name), its artist (or what
/// the station is), and the station with its listeners.
class _Lines extends StatelessWidget {
  const _Lines({required this.model, required this.station});

  final TvPlayerModel model;
  final Station station;

  @override
  Widget build(BuildContext context) {
    final item = model.isPlaylist ? model.playlistItem : null;
    final isRadio = !station.isTv && !station.isPlaylist;
    final hasSong = isRadio && station.songTitle.isNotEmpty;
    final title = item?.title ?? (hasSong ? station.songTitle : station.title);
    final subtitle = hasSong
        ? station.songArtist
        : isRadio
            ? ''
            : TvHomeText.cardSubtitle(station);
    return Column(
      mainAxisAlignment: MainAxisAlignment.center,
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        _Status(isPlaying: model.isPlaying),
        const SizedBox(height: 5),
        _Switching(
          text: title,
          style: const TextStyle(
            color: Colors.white,
            fontSize: 22,
            fontWeight: FontWeight.w800,
            height: 1.2,
          ),
        ),
        if (subtitle.isNotEmpty)
          _Switching(
            text: subtitle,
            style: const TextStyle(
              color: TvColors.textSecondary,
              fontSize: 14,
              height: 1.3,
            ),
          ),
        const SizedBox(height: 4),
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
      spacing: 6,
      children: [
        TvPlayingBars(
            isPlaying: isPlaying, height: 10, color: TvLook.primaryBright),
        const Text(
          'SE AUDE ACUM',
          style: TextStyle(
            color: TvLook.primaryBright,
            fontSize: 10.5,
            fontWeight: FontWeight.w700,
            letterSpacing: 1,
          ),
        ),
      ],
    );
  }
}

/// One line that fades to the next song.
class _Switching extends StatelessWidget {
  const _Switching({required this.text, required this.style});

  final String text;
  final TextStyle style;

  @override
  Widget build(BuildContext context) {
    return AnimatedSwitcher(
      duration: TvLook.contentChange,
      layoutBuilder: (current, previous) => Stack(
        alignment: Alignment.centerLeft,
        children: [...previous, if (current != null) current],
      ),
      child: Text(
        text,
        key: ValueKey(text),
        maxLines: 1,
        overflow: TextOverflow.ellipsis,
        style: style,
      ),
    );
  }
}

/// "RVE SUCEAVA  🎧 73".
class _StationLine extends StatelessWidget {
  const _StationLine({required this.station});

  final Station station;

  static const _style = TextStyle(
    color: TvColors.textTertiary,
    fontSize: 10.5,
    fontWeight: FontWeight.w700,
    letterSpacing: 0.8,
  );

  @override
  Widget build(BuildContext context) {
    final listeners = (station.totalListeners as int?) ?? 0;
    return Row(
      children: [
        Flexible(
          child: Text(
            (station.title as String).toUpperCase(),
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: _style,
          ),
        ),
        if (listeners > 0) ...[
          const SizedBox(width: 10),
          const Icon(Icons.headphones_rounded,
              size: 11, color: TvColors.textTertiary),
          const SizedBox(width: 3),
          Text('$listeners', style: _style.copyWith(letterSpacing: 0)),
        ],
      ],
    );
  }
}
