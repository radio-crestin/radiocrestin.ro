import 'package:flutter/material.dart';

import '../tv_theme.dart';
import 'tv_focusable.dart';

/// A round button of the Android TV app, as Apple TV draws its own.
///
/// At rest a dark translucent disc with a thin light edge and a white
/// symbol, which reads over bright pictures and dark ones; in focus it turns
/// white, grows and casts a shadow, its symbol dark (pink on the primary
/// button, which is pink at rest). No name under it: TalkBack reads
/// [label]. Mirrors `CircleControl.swift` on Apple TV.
class TvCircleButton extends StatelessWidget {
  const TvCircleButton({
    super.key,
    required this.icon,
    required this.label,
    required this.onPressed,
    this.size = TvLook.playerButtonSide,
    this.isPrimary = false,
    this.isLoading = false,
    this.tint,
    this.focusNode,
    this.autofocus = false,
    this.onArrow,
    this.onLongPress,
    this.onFocusChange,
  });

  final IconData icon;
  final String label;
  final VoidCallback onPressed;
  final double size;

  /// The brand pink play button.
  final bool isPrimary;

  /// A spinner in place of the symbol, while a station connects.
  final bool isLoading;

  /// The symbol's colour at rest, for a chosen state (a pink heart).
  final Color? tint;
  final FocusNode? focusNode;
  final bool autofocus;
  final KeyEventResult Function(TraversalDirection direction)? onArrow;
  final VoidCallback? onLongPress;
  final ValueChanged<bool>? onFocusChange;

  @override
  Widget build(BuildContext context) {
    return TvFocusable(
      focusNode: focusNode,
      autofocus: autofocus,
      onSelect: onPressed,
      onLongPress: onLongPress,
      onArrow: onArrow,
      onFocusChange: onFocusChange,
      semanticLabel: label,
      builder: (context, focused, _) => AnimatedScale(
        scale: focused ? 1.12 : 1,
        duration: TvLook.focusChange,
        curve: Curves.easeOut,
        child: AnimatedContainer(
          duration: TvLook.focusChange,
          curve: Curves.easeOut,
          width: size,
          height: size,
          decoration: BoxDecoration(
            shape: BoxShape.circle,
            color: _fill(focused),
            // A thin light edge: the dark disc still shows on a dark screen.
            border: Border.all(
              color: focused || isPrimary ? Colors.transparent : _restEdge,
            ),
            boxShadow: focused
                ? const [
                    BoxShadow(
                      color: Color(0x66000000),
                      blurRadius: 14,
                      offset: Offset(0, 6),
                    ),
                  ]
                : null,
          ),
          child: Center(child: _symbol(focused)),
        ),
      ),
    );
  }

  /// At rest a dark disc, not a white veil: a white symbol on a white
  /// veil vanished over a bright picture or video.
  static const _restFill = Color(0x8C1C1C1E);
  static const _restEdge = Color(0x40FFFFFF);

  Color _fill(bool focused) {
    if (focused) return Colors.white;
    return isPrimary ? TvColors.primary : _restFill;
  }

  Color _symbolColor(bool focused) {
    if (isPrimary) return focused ? TvColors.primary : Colors.white;
    if (focused) return tint ?? const Color(0xFF1C1C1E);
    return tint ?? Colors.white;
  }

  Widget _symbol(bool focused) {
    final color = _symbolColor(focused);
    // Swapped at once, without a fade, as the phone's play button does.
    if (isLoading) {
      return SizedBox.square(
        dimension: size * 0.42,
        child: CircularProgressIndicator(strokeWidth: 2.5, color: color),
      );
    }
    return AnimatedSwitcher(
      duration: const Duration(milliseconds: 150),
      child: Icon(icon, key: ValueKey(icon), size: size * 0.42, color: color),
    );
  }
}

/// "Înapoi" in a capsule, top left, as Apple TV's back button.
class TvBackButton extends StatelessWidget {
  const TvBackButton({
    super.key,
    this.title = 'Înapoi',
    required this.onPressed,
    this.focusNode,
    this.autofocus = false,
    this.onArrow,
  });

  final String title;
  final VoidCallback onPressed;
  final FocusNode? focusNode;
  final bool autofocus;
  final KeyEventResult Function(TraversalDirection direction)? onArrow;

  @override
  Widget build(BuildContext context) {
    return TvCapsuleButton(
      title: title,
      icon: Icons.chevron_left_rounded,
      focusNode: focusNode,
      autofocus: autofocus,
      onPressed: onPressed,
      onArrow: onArrow,
    );
  }
}

/// Words in a capsule, after an [icon] when it has one, as Apple TV's
/// capsule buttons: the buttons' fill at rest, black on white in focus, a
/// little larger.
class TvCapsuleButton extends StatelessWidget {
  const TvCapsuleButton({
    super.key,
    required this.title,
    this.icon,
    this.height = 36,
    this.fontSize = 14,
    required this.onPressed,
    this.focusNode,
    this.autofocus = false,
    this.onArrow,
  });

  final String title;
  final IconData? icon;
  final double height;
  final double fontSize;
  final VoidCallback onPressed;
  final FocusNode? focusNode;
  final bool autofocus;
  final KeyEventResult Function(TraversalDirection direction)? onArrow;

  @override
  Widget build(BuildContext context) {
    final icon = this.icon;
    return TvFocusable(
      focusNode: focusNode,
      autofocus: autofocus,
      onSelect: onPressed,
      onArrow: onArrow,
      semanticLabel: title,
      builder: (context, focused, _) {
        final color = focused ? const Color(0xFF1C1C1E) : Colors.white;
        return AnimatedScale(
          scale: focused ? 1.06 : 1,
          duration: TvLook.focusChange,
          child: AnimatedContainer(
            duration: TvLook.focusChange,
            height: height,
            padding: const EdgeInsets.symmetric(horizontal: 16),
            decoration: BoxDecoration(
              color: focused ? Colors.white : TvLook.buttonFill,
              borderRadius: BorderRadius.circular(height / 2),
            ),
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                if (icon != null) ...[
                  Icon(icon, size: 22, color: color),
                  const SizedBox(width: 4),
                ],
                Text(
                  title,
                  style: TextStyle(
                    color: color,
                    fontSize: fontSize,
                    fontWeight: FontWeight.w600,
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
