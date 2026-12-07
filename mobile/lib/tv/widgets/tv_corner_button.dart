import 'package:flutter/material.dart';

import '../tv_theme.dart';
import 'tv_circle_button.dart';

/// A button of a top right corner, as Apple TV's `CornerSlot`: its name
/// shows under it only while it is selected, hanging below without
/// widening it, so the buttons keep their spacing.
class TvCornerButton extends StatelessWidget {
  const TvCornerButton({
    super.key,
    required this.focusNode,
    required this.icon,
    required this.name,
    required this.onPressed,
    required this.onArrow,
    this.tint,
  });

  final FocusNode focusNode;
  final IconData icon;
  final String name;
  final VoidCallback onPressed;
  final KeyEventResult Function(TraversalDirection to) onArrow;
  final Color? tint;

  /// Room on each side for a name wider than its button.
  static const _nameOverhang = 60.0;

  @override
  Widget build(BuildContext context) {
    const side = TvLook.cornerButtonSide;
    return Stack(
      clipBehavior: Clip.none,
      children: [
        TvCircleButton(
          icon: icon,
          label: name,
          size: side,
          tint: tint,
          focusNode: focusNode,
          onArrow: onArrow,
          onPressed: onPressed,
        ),
        Positioned(
          top: side + 9,
          left: -_nameOverhang,
          right: -_nameOverhang,
          child: IgnorePointer(
            child: ExcludeSemantics(
              child: ListenableBuilder(
                listenable: focusNode,
                builder: (context, _) => AnimatedOpacity(
                  opacity: focusNode.hasFocus ? 1 : 0,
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
