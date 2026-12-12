import 'package:flutter/material.dart';

import '../tv_theme.dart';
import 'tv_circle_button.dart';

/// A button of a top right corner, as Apple TV's `CornerSlot`: its name
/// shows under it only while it is selected ([TvNameUnder]).
class TvCornerButton extends StatelessWidget {
  const TvCornerButton({
    super.key,
    required this.focusNode,
    required this.icon,
    required this.name,
    required this.onPressed,
    required this.onArrow,
    this.tint,
    this.isLoading = false,
  });

  final FocusNode focusNode;
  final IconData icon;
  final String name;
  final VoidCallback onPressed;
  final KeyEventResult Function(TraversalDirection to) onArrow;
  final Color? tint;

  /// A spinner in place of the icon: the fireplace while it downloads.
  final bool isLoading;

  @override
  Widget build(BuildContext context) {
    const side = TvLook.cornerButtonSide;
    return TvNameUnder(
      focusNode: focusNode,
      name: name,
      height: side,
      child: TvCircleButton(
        icon: icon,
        label: name,
        size: side,
        tint: tint,
        isLoading: isLoading,
        focusNode: focusNode,
        onArrow: onArrow,
        onPressed: onPressed,
      ),
    );
  }
}

/// A button's name, shown centred under it only while it is selected,
/// fading in; it hangs below [height] without widening the button, so
/// nothing beside it moves. TalkBack reads the button's own label.
///
/// It goes at once when the focus leaves: one name at a time under a
/// row, never the one leaving fading out under the one coming (a long one,
/// as the fireplace's download, reaches under its neighbours).
class TvNameUnder extends StatelessWidget {
  const TvNameUnder({
    super.key,
    required this.focusNode,
    required this.name,
    required this.height,
    required this.child,
  });

  final FocusNode focusNode;
  final String name;

  /// From the top of [child] to where its name hangs (a gap under it).
  final double height;
  final Widget child;

  /// Room on each side for a name wider than its button.
  static const _overhang = 60.0;

  @override
  Widget build(BuildContext context) {
    return Stack(
      clipBehavior: Clip.none,
      children: [
        child,
        Positioned(
          top: height + 9,
          left: -_overhang,
          right: -_overhang,
          child: IgnorePointer(
            child: ExcludeSemantics(
              child: ListenableBuilder(
                listenable: focusNode,
                builder: (context, _) => AnimatedOpacity(
                  opacity: focusNode.hasFocus ? 1 : 0,
                  duration: focusNode.hasFocus
                      ? TvLook.focusChange
                      : Duration.zero,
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
