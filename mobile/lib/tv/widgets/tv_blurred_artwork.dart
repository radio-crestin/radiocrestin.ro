import 'dart:ui' as ui;

import 'package:extended_image/extended_image.dart';
import 'package:flutter/material.dart';

import '../../types/Station.dart';
import '../../utils.dart';

/// A station's artwork as a soft wash of its colours, for a backdrop.
///
/// The picture is decoded a few pixels wide and stretched with smoothing,
/// which blurs it at no cost: a blur filter over the screen took a frame's
/// budget on a low-end Android TV box. Another station's wash replaces the
/// last one at once, painted with an alpha as it comes ([_fadeIn]), never
/// through an opacity layer.
class TvBlurredArtwork extends StatelessWidget {
  const TvBlurredArtwork({super.key, required this.station, this.dim = 0.5});

  final Station station;

  /// How much black lies over the wash, for the text on it.
  final double dim;

  static const _pixels = 12;
  static const _fadeIn = Duration(milliseconds: 400);

  @override
  Widget build(BuildContext context) {
    final url = Utils.getStationThumbnailUrl(station.rawStationData);
    return Stack(
      fit: StackFit.expand,
      children: [
        if (url.isNotEmpty)
          ExtendedImage.network(
            url,
            key: ValueKey(url),
            cache: true,
            cacheWidth: _pixels,
            fit: BoxFit.cover,
            filterQuality: FilterQuality.medium,
            gaplessPlayback: true,
            loadStateChanged: (state) {
              if (state.extendedImageLoadState != LoadState.completed) {
                return const SizedBox.shrink();
              }
              return _FadingImage(image: state.extendedImageInfo?.image);
            },
          ),
        ColoredBox(color: Colors.black.withValues(alpha: dim)),
      ],
    );
  }
}

class _FadingImage extends StatelessWidget {
  const _FadingImage({required this.image});

  final ui.Image? image;

  @override
  Widget build(BuildContext context) {
    if (image == null) return const SizedBox.shrink();
    return TweenAnimationBuilder<double>(
      tween: Tween(begin: 0, end: 1),
      duration: TvBlurredArtwork._fadeIn,
      builder: (context, t, _) => RawImage(
        image: image,
        fit: BoxFit.cover,
        filterQuality: FilterQuality.medium,
        opacity: AlwaysStoppedAnimation(t),
      ),
    );
  }
}
