import 'package:flutter/material.dart';

import '../../types/Station.dart';
import '../tv_theme.dart';
import '../widgets/tv_artwork.dart';
import '../widgets/tv_focusable.dart';

/// The station after this one, named with its logo, over a YouTube
/// station's "up next" card (the user: "add also a button above the
/// playlist to continue to the next station"): a press tunes it in as the
/// channel key does. Apple TV's `NextStationButton`, its sizes halved.
class TvNextStationButton extends StatelessWidget {
  const TvNextStationButton({
    super.key,
    required this.station,
    required this.onPressed,
    this.focusNode,
    this.onArrow,
  });

  final Station station;
  final VoidCallback onPressed;
  final FocusNode? focusNode;
  final KeyEventResult Function(TraversalDirection to)? onArrow;

  static const _logoSide = 22.0;

  @override
  Widget build(BuildContext context) {
    return TvFocusable(
      focusNode: focusNode,
      onSelect: onPressed,
      onArrow: onArrow,
      semanticLabel: 'Postul următor: ${station.title}',
      builder: (context, focused, _) {
        final ink = focused ? const Color(0xFF1C1C1E) : Colors.white;
        final soft = focused ? const Color(0x991C1C1E) : TvColors.textSecondary;
        return AnimatedScale(
          scale: focused ? 1.06 : 1,
          duration: TvLook.focusChange,
          child: AnimatedContainer(
            duration: TvLook.focusChange,
            padding: const EdgeInsets.fromLTRB(5, 4, 12, 4),
            decoration: BoxDecoration(
              color: focused ? Colors.white : TvLook.buttonFill,
              borderRadius: BorderRadius.circular(20),
            ),
            child: ExcludeSemantics(
              child: Row(
                mainAxisSize: MainAxisSize.min,
                spacing: 7,
                children: [
                  ClipRRect(
                    borderRadius: BorderRadius.circular(4),
                    child: SizedBox.square(
                      dimension: _logoSide,
                      child: TvArtwork(station: station),
                    ),
                  ),
                  Column(
                    mainAxisSize: MainAxisSize.min,
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text('Postul următor',
                          style: TextStyle(
                              color: soft,
                              fontSize: 9,
                              fontWeight: FontWeight.w600)),
                      Text(station.title,
                          maxLines: 1,
                          style: TextStyle(
                              color: ink,
                              fontSize: 12,
                              fontWeight: FontWeight.w600)),
                    ],
                  ),
                  Icon(Icons.chevron_right_rounded, size: 16, color: ink),
                ],
              ),
            ),
          ),
        );
      },
    );
  }
}
