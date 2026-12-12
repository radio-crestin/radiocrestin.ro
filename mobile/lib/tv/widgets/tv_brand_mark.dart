import 'package:flutter/material.dart';

import '../tv_theme.dart';

/// The brand in the top left corner of a full screen: the main screen's,
/// and the resting screens' in the same place, so they read as the app's
/// (Apple TV's `brandInCorner`). Goes in a full-screen [Stack].
class TvBrandInCorner extends StatelessWidget {
  const TvBrandInCorner({super.key, this.opacity});

  /// How it comes in with a resting screen; a small area, faded on its own.
  final Animation<double>? opacity;

  @override
  Widget build(BuildContext context) {
    const brand = ExcludeSemantics(child: TvBrandMark());
    final fading = opacity;
    return Positioned(
      // On the middle of the corner buttons' line.
      top: TvLook.topBarTop + 5,
      left: TvLook.margin,
      child: fading == null
          ? brand
          : FadeTransition(opacity: fading, child: brand),
    );
  }
}

/// The app's icon and name, top left, as on Apple TV.
class TvBrandMark extends StatelessWidget {
  const TvBrandMark({super.key});

  @override
  Widget build(BuildContext context) {
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        ClipRRect(
          borderRadius: BorderRadius.circular(6),
          child: Image.asset(
            'assets/icons/ic_logo_filled.png',
            width: 26,
            height: 26,
            cacheWidth: 64,
          ),
        ),
        const SizedBox(width: 9),
        const Text(
          'Radio Creștin',
          style: TextStyle(
            color: Colors.white,
            fontSize: 14,
            fontWeight: FontWeight.w600,
          ),
        ),
      ],
    );
  }
}
