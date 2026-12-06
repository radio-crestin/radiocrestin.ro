import 'package:flutter/material.dart';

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
          'Radio Crestin',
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
