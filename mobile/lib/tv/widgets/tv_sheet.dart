import 'package:flutter/material.dart';

import '../tv_theme.dart';
import 'tv_focusable.dart';

/// Opens a sheet over the screen, as Apple TV's sheets: a dark panel in
/// the middle over a dimmed screen. Back closes it.
///
/// Only the panel scales and fades in; the dim behind it is a plain
/// colour, never a layer over the screen.
Future<T?> showTvSheet<T>(
  BuildContext context, {
  required WidgetBuilder builder,
  Color barrier = const Color(0xB3000000),
}) {
  return showGeneralDialog<T>(
    context: context,
    barrierDismissible: true,
    barrierLabel: 'Închide',
    barrierColor: barrier,
    transitionDuration: const Duration(milliseconds: 200),
    transitionBuilder: (context, animation, _, child) {
      final curved =
          CurvedAnimation(parent: animation, curve: Curves.easeOutCubic);
      return FadeTransition(
        opacity: curved,
        child: ScaleTransition(
          scale: Tween(begin: 0.96, end: 1.0).animate(curved),
          child: child,
        ),
      );
    },
    pageBuilder: (context, _, __) => Center(child: builder(context)),
  );
}

/// The panel of a [showTvSheet].
class TvSheetPanel extends StatelessWidget {
  const TvSheetPanel({super.key, required this.child, this.width = 560});

  final Widget child;
  final double width;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: width,
      padding: const EdgeInsets.all(24),
      decoration: BoxDecoration(
        color: const Color(0xF21C1C1E),
        borderRadius: BorderRadius.circular(20),
        border: Border.all(color: const Color(0x14FFFFFF)),
        boxShadow: const [BoxShadow(color: Color(0x99000000), blurRadius: 40)],
      ),
      child: Material(type: MaterialType.transparency, child: child),
    );
  }
}

/// A modal's way out, as Apple TV's own alerts and sheets end: "Gata",
/// besides the remote's Back. Never a ✕ nor "Înapoi".
///
/// The modal opens on its content, not on it; only when it is the modal's
/// one control (a QR code to scan) it takes the focus ([isOnlyControl]).
class TvDoneButton extends StatelessWidget {
  const TvDoneButton({
    super.key,
    required this.onPressed,
    this.fillsWidth = false,
    this.isOnlyControl = false,
    this.focusNode,
    this.onArrow,
  });

  final VoidCallback onPressed;

  /// Across the sheet, as the buttons of a tvOS alert; else a capsule
  /// beside the modal's other buttons.
  final bool fillsWidth;
  final bool isOnlyControl;
  final FocusNode? focusNode;
  final KeyEventResult Function(TraversalDirection direction)? onArrow;

  @override
  Widget build(BuildContext context) {
    return TvPillButton(
      label: 'Gata',
      onPressed: onPressed,
      autofocus: isOnlyControl,
      fillsWidth: fillsWidth,
      focusNode: focusNode,
      onArrow: onArrow,
      height: fillsWidth ? 40 : 34,
    );
  }
}

/// A capsule with words: "Gata", "Anulează", a choice.
///
/// At rest translucent (pink when [isChosen]); in focus white with dark
/// words, a little larger.
class TvPillButton extends StatelessWidget {
  const TvPillButton({
    super.key,
    required this.label,
    required this.onPressed,
    this.isChosen = false,
    this.autofocus = false,
    this.focusNode,
    this.icon,
    this.height = 34,
    this.fillsWidth = false,
    this.onArrow,
  });

  final String label;
  final VoidCallback onPressed;
  final bool isChosen;
  final bool autofocus;
  final FocusNode? focusNode;
  final IconData? icon;
  final double height;

  /// As wide as its room, its words in the middle: a rounded bar.
  final bool fillsWidth;
  final KeyEventResult Function(TraversalDirection direction)? onArrow;

  @override
  Widget build(BuildContext context) {
    return TvFocusable(
      autofocus: autofocus,
      focusNode: focusNode,
      onSelect: onPressed,
      onArrow: onArrow,
      semanticLabel: label,
      builder: (context, focused, _) {
        final fill = focused
            ? Colors.white
            : isChosen
                ? TvColors.primary
                : TvLook.buttonFill;
        final ink = focused ? const Color(0xFF1C1C1E) : Colors.white;
        return AnimatedScale(
          // A wide bar grows less: the same few points on each side.
          scale: focused ? (fillsWidth ? 1.03 : 1.06) : 1,
          duration: TvLook.focusChange,
          child: AnimatedContainer(
            duration: TvLook.focusChange,
            height: height,
            width: fillsWidth ? double.infinity : null,
            padding: const EdgeInsets.symmetric(horizontal: 16),
            decoration: BoxDecoration(
              color: fill,
              borderRadius:
                  BorderRadius.circular(fillsWidth ? 10 : height / 2),
            ),
            child: Row(
              mainAxisSize: fillsWidth ? MainAxisSize.max : MainAxisSize.min,
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                if (icon != null) ...[
                  Icon(icon, size: 16, color: ink),
                  const SizedBox(width: 6),
                ],
                Text(
                  label,
                  style: TextStyle(
                    color: ink,
                    fontSize: fillsWidth ? 14 : 13,
                    fontWeight: isChosen ? FontWeight.w700 : FontWeight.w600,
                  ),
                ),
              ],
            ),
          ),
        );
      },
    );
  }
}

/// A sheet's title and the sentence under it.
class TvSheetHeading extends StatelessWidget {
  const TvSheetHeading({super.key, required this.title, this.explanation});

  final String title;
  final String? explanation;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          title,
          style: const TextStyle(
            color: Colors.white,
            fontSize: 22,
            fontWeight: FontWeight.w800,
          ),
        ),
        if (explanation != null) ...[
          const SizedBox(height: 6),
          Text(
            explanation!,
            style: const TextStyle(
              color: TvColors.textSecondary,
              fontSize: 12.5,
              height: 1.35,
            ),
          ),
        ],
      ],
    );
  }
}
