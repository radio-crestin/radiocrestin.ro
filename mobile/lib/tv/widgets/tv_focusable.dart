import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

/// Builds a focusable's look for whether it has the focus.
typedef TvFocusBuilder = Widget Function(
  BuildContext context,
  bool focused,
  Widget? child,
);

/// Something the Android TV remote can focus and press, and hold.
///
/// A press on the remote's centre button calls [onSelect]. With
/// [onLongPress] set, holding the button for [longPressDelay] calls it
/// instead, as holding a card on Apple TV opens its menu; the press then
/// counts when the button is let go. The remote's Menu key (or a
/// keyboard's context-menu key) calls [onLongPress] too.
///
/// [onArrow] sees the arrows first: a page that steers the focus itself
/// (the home screen's rows) answers [KeyEventResult.handled]; ignored
/// arrows go on to the D-pad navigator's geometric traversal.
class TvFocusable extends StatefulWidget {
  const TvFocusable({
    super.key,
    this.focusNode,
    this.autofocus = false,
    this.onSelect,
    this.onLongPress,
    this.onArrow,
    this.onFocusChange,
    this.scrollIntoView = false,
    this.semanticLabel,
    required this.builder,
    this.child,
  });

  final FocusNode? focusNode;
  final bool autofocus;
  final VoidCallback? onSelect;
  final VoidCallback? onLongPress;
  final KeyEventResult Function(TraversalDirection direction)? onArrow;
  final ValueChanged<bool>? onFocusChange;

  /// Scrolls the nearest scrollable to show this one as it takes focus.
  final bool scrollIntoView;

  /// Read by TalkBack for this control.
  final String? semanticLabel;
  final TvFocusBuilder builder;
  final Widget? child;

  /// How long the centre button is held before it counts as held.
  static const longPressDelay = Duration(milliseconds: 450);

  /// The remote's OK and the keys that count as it.
  static final selectKeys = {
    LogicalKeyboardKey.select,
    LogicalKeyboardKey.enter,
    LogicalKeyboardKey.numpadEnter,
    LogicalKeyboardKey.space,
    LogicalKeyboardKey.gameButtonA,
  };

  static final _arrows = {
    LogicalKeyboardKey.arrowUp: TraversalDirection.up,
    LogicalKeyboardKey.arrowDown: TraversalDirection.down,
    LogicalKeyboardKey.arrowLeft: TraversalDirection.left,
    LogicalKeyboardKey.arrowRight: TraversalDirection.right,
  };

  @override
  State<TvFocusable> createState() => _TvFocusableState();
}

class _TvFocusableState extends State<TvFocusable> {
  FocusNode? _ownNode;
  FocusNode get _node => widget.focusNode ?? (_ownNode ??= FocusNode());
  bool _focused = false;

  /// Set while the centre button, pressed here, is down.
  bool _pressing = false;
  bool _heldLong = false;
  Timer? _holdTimer;

  @override
  void didUpdateWidget(TvFocusable oldWidget) {
    super.didUpdateWidget(oldWidget);
    // Another node, handed over without a focus change to report: the
    // look follows the new node, not the old one's focus.
    if (oldWidget.focusNode != widget.focusNode) _focused = _node.hasFocus;
  }

  @override
  void dispose() {
    _holdTimer?.cancel();
    _ownNode?.dispose();
    super.dispose();
  }

  void _focusChanged(bool focused) {
    if (focused == _focused) return;
    setState(() => _focused = focused);
    if (!focused) _endPress();
    widget.onFocusChange?.call(focused);
    if (focused && widget.scrollIntoView) _scrollIntoView();
  }

  void _scrollIntoView() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || !_focused) return;
      Scrollable.ensureVisible(
        context,
        alignment: 0.5,
        duration: const Duration(milliseconds: 250),
        curve: Curves.easeOutCubic,
      );
    });
  }

  KeyEventResult _onKey(FocusNode node, KeyEvent event) {
    final key = event.logicalKey;
    if (TvFocusable.selectKeys.contains(key)) return _onSelectKey(event);
    if (key == LogicalKeyboardKey.contextMenu &&
        widget.onLongPress != null) {
      if (event is KeyDownEvent) widget.onLongPress!();
      return KeyEventResult.handled;
    }
    final direction = TvFocusable._arrows[key];
    if (direction != null && event is! KeyUpEvent) {
      return widget.onArrow?.call(direction) ?? KeyEventResult.ignored;
    }
    return KeyEventResult.ignored;
  }

  KeyEventResult _onSelectKey(KeyEvent event) {
    if (widget.onLongPress == null) {
      if (event is KeyDownEvent) widget.onSelect?.call();
      return widget.onSelect == null
          ? KeyEventResult.ignored
          : KeyEventResult.handled;
    }
    switch (event) {
      case KeyDownEvent():
        _pressing = true;
        _heldLong = false;
        _holdTimer?.cancel();
        _holdTimer = Timer(TvFocusable.longPressDelay, _onHeld);
      case KeyUpEvent():
        // A key let go here that was pressed elsewhere (on the menu that
        // a hold opened, say) is not a press.
        final pressed = _pressing && !_heldLong;
        _endPress();
        if (pressed) widget.onSelect?.call();
      case KeyRepeatEvent():
        // Android repeats a key only while it is held: that is a hold,
        // whatever the timer says.
        if (_pressing && !_heldLong) _onHeld();
    }
    return KeyEventResult.handled;
  }

  void _onHeld() {
    if (!_pressing || _heldLong || !mounted) return;
    _holdTimer?.cancel();
    _heldLong = true;
    widget.onLongPress?.call();
  }

  void _endPress() {
    _holdTimer?.cancel();
    _pressing = false;
  }

  @override
  Widget build(BuildContext context) {
    return Semantics(
      button: true,
      label: widget.semanticLabel,
      onTap: widget.onSelect,
      onLongPress: widget.onLongPress,
      child: Focus(
        focusNode: _node,
        autofocus: widget.autofocus,
        onFocusChange: _focusChanged,
        onKeyEvent: _onKey,
        child: widget.builder(context, _focused, widget.child),
      ),
    );
  }
}
