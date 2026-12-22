import 'dart:ui' show ImageFilter;

import 'package:flutter/material.dart';
import 'package:flutter/physics.dart';

import '../tv_theme.dart';
import 'tv_focusable.dart';

/// Whether a corner's menu shows: a press on Settings opens it and another
/// closes it; Back from a row closes it too, and so does the focus that
/// leaves Settings and the menu ([TvCornerMenu]).
class TvCornerMenuController extends ChangeNotifier {
  bool _isOpen = false;

  bool get isOpen => _isOpen;

  void open() => _set(true);

  void close() => _set(false);

  void _set(bool open) {
    if (open == _isOpen) return;
    _isOpen = open;
    notifyListeners();
  }
}

/// The menu under Settings in a top right corner, as Apple TV's
/// `CornerMenu` (the user: "melodii recente, distribuie, semineu, somn
/// should be moved in an automatically opened menu when going to
/// settings", then "the quick settings menu should be opened on click not
/// on hover"): a press on Settings opens it, a see-through panel that
/// grows out of the button with a quick spring, and shrinks back into it
/// once closed ([TvCornerMenuController]); its rows light up white under
/// the focus.
///
/// Its rows mount only while it shows. Without rows there is no menu: a
/// press on Settings opens all the settings.
class TvCornerMenu extends StatefulWidget {
  const TvCornerMenu({
    super.key,
    required this.controller,
    required this.settings,
    required this.rowFocus,
    required this.rows,
  });

  final TvCornerMenuController controller;

  /// Settings' button: the menu stays open while it or a row has the
  /// focus.
  final FocusNode settings;

  /// The rows' own focus, top to bottom, as [rows].
  final List<FocusNode> rowFocus;

  /// Its rows, top to bottom ([TvCornerMenuRow]); none: no menu.
  final List<Widget> rows;

  /// Apple TV's sizes, halved (1920×1080 points, 960×540 dp).
  static const width = 270.0;

  /// From the buttons' line to the menu, close under them (the user:
  /// "make it a bit closer to the buttons"): Settings' name hides while
  /// the menu hangs under it.
  static const gap = 11.0;

  @override
  State<TvCornerMenu> createState() => _TvCornerMenuState();
}

class _TvCornerMenuState extends State<TvCornerMenu>
    with SingleTickerProviderStateMixin {
  /// The system menus' quick spring (Apple TV: response 0.32 s, damping
  /// 0.86).
  static final _spring =
      SpringDescription.withDampingRatio(mass: 1, stiffness: 385, ratio: 0.86);

  late final _shown = AnimationController(vsync: this);

  /// Whether it shows, or grows to: open, with rows.
  bool _isOpen = false;

  @override
  void initState() {
    super.initState();
    _listen(widget);
    _isOpen = _opens;
    _shown.value = _isOpen ? 1 : 0;
  }

  @override
  void didUpdateWidget(TvCornerMenu oldWidget) {
    super.didUpdateWidget(oldWidget);
    _forget(oldWidget);
    _listen(widget);
    _onController();
  }

  @override
  void dispose() {
    _forget(widget);
    _shown.dispose();
    super.dispose();
  }

  static List<FocusNode> _watched(TvCornerMenu menu) =>
      [menu.settings, ...menu.rowFocus];

  void _listen(TvCornerMenu menu) {
    menu.controller.addListener(_onController);
    for (final node in _watched(menu)) {
      node.addListener(_onFocus);
    }
  }

  void _forget(TvCornerMenu menu) {
    menu.controller.removeListener(_onController);
    for (final node in _watched(menu)) {
      node.removeListener(_onFocus);
    }
  }

  bool get _opens => widget.controller.isOpen && widget.rows.isNotEmpty;

  /// The focus left Settings and the menu: it closes. Not under a sheet or
  /// a menu one of its rows opened (the songs, the sleep delays, Settings):
  /// their focus comes back to the row.
  void _onFocus() {
    if (!widget.controller.isOpen) return;
    if (_watched(widget).any((node) => node.hasFocus)) return;
    if (!(ModalRoute.isCurrentOf(context) ?? true)) return;
    widget.controller.close();
  }

  void _onController() {
    final open = _opens;
    if (open == _isOpen) return;
    setState(() => _isOpen = open);
    _shown
        .animateWith(SpringSimulation(_spring, _shown.value, open ? 1 : 0, 0));
  }

  @override
  Widget build(BuildContext context) {
    if (widget.rows.isEmpty) return const SizedBox.shrink();
    return AnimatedBuilder(
      animation: _shown,
      builder: (context, child) {
        final shown = _shown.value;
        // Closed: the spring settles within a hair of 0, not on it.
        if (!_isOpen && shown < 0.01) return const SizedBox.shrink();
        // Out of the button: from 0.6 as it opens; back to 0.85 as it
        // closes, a shorter way.
        final scale = _isOpen ? 0.6 + 0.4 * shown : 0.85 + 0.15 * shown;
        return Opacity(
          opacity: shown,
          child: Transform.scale(
            scale: scale,
            alignment: Alignment.topRight,
            child: child,
          ),
        );
      },
      child: _Panel(rows: widget.rows),
    );
  }
}

/// Clear glass, as Apple TV's: what is behind shows through, lightly
/// blurred (the user: "the background easier to see"), over a light dim
/// that keeps the rows legible, with a fine light edge that draws it on a
/// dark picture. The blur covers the panel alone, and only while it shows.
class _Panel extends StatelessWidget {
  const _Panel({required this.rows});

  final List<Widget> rows;

  static const _shape = BorderRadius.all(Radius.circular(15));

  @override
  Widget build(BuildContext context) {
    return DecoratedBox(
      decoration: const BoxDecoration(
        borderRadius: _shape,
        boxShadow: [
          BoxShadow(
              color: Color(0x40000000), blurRadius: 15, offset: Offset(0, 7)),
        ],
      ),
      child: ClipRRect(
        borderRadius: _shape,
        child: BackdropFilter(
          filter: ImageFilter.blur(sigmaX: 8, sigmaY: 8),
          child: Container(
            width: TvCornerMenu.width,
            // Room for the focused row's lift inside the panel.
            padding: const EdgeInsets.all(8),
            decoration: BoxDecoration(
              color: const Color(0x38000000),
              borderRadius: _shape,
              border: Border.all(color: const Color(0x38FFFFFF)),
            ),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              spacing: 2,
              children: rows,
            ),
          ),
        ),
      ),
    );
  }
}

/// A row of [TvCornerMenu]: an icon, a name, and on the right what it is
/// set to (the sleep timer's end, the fire's download). Clear at rest;
/// under the focus a white rounded row, its text turned dark, lifted a
/// little, as in the system's menus.
class TvCornerMenuRow extends StatelessWidget {
  const TvCornerMenuRow({
    super.key,
    required this.focusNode,
    required this.icon,
    required this.title,
    this.detail,
    this.isLoading = false,
    this.isOn = false,
    required this.onPressed,
    required this.onArrow,
  });

  final FocusNode focusNode;
  final IconData icon;
  final String title;
  final String? detail;

  /// A spinner in place of the icon: the fire's download.
  final bool isLoading;

  /// Pink while what it turns on is on (the fire, the sleep timer); dark
  /// on the focus's white, which pink would not read on.
  final bool isOn;
  final VoidCallback onPressed;
  final KeyEventResult Function(TraversalDirection to) onArrow;

  static const height = 34.0;
  static const _change = Duration(milliseconds: 180);

  @override
  Widget build(BuildContext context) {
    final detail = this.detail;
    return TvFocusable(
      focusNode: focusNode,
      onSelect: onPressed,
      onArrow: onArrow,
      semanticLabel: detail == null ? title : '$title, $detail',
      builder: (context, focused, _) {
        final ink = focused ? const Color(0xFF141414) : Colors.white;
        final tint = isOn && !focused ? TvColors.primary : ink;
        return AnimatedScale(
          scale: focused ? 1.02 : 1,
          duration: _change,
          curve: Curves.easeOut,
          child: AnimatedContainer(
            duration: _change,
            curve: Curves.easeOut,
            height: height,
            padding: const EdgeInsets.symmetric(horizontal: 11),
            decoration: BoxDecoration(
              color: focused ? Colors.white : const Color(0x00FFFFFF),
              borderRadius: const BorderRadius.all(Radius.circular(9)),
              boxShadow: [
                BoxShadow(
                  color: Color.fromRGBO(0, 0, 0, focused ? 0.25 : 0),
                  blurRadius: 6,
                  offset: const Offset(0, 3),
                ),
              ],
            ),
            child: Row(
              children: [
                SizedBox(
                  width: 18,
                  child: Center(
                    child: isLoading
                        ? SizedBox.square(
                            dimension: 11,
                            child: CircularProgressIndicator(
                                strokeWidth: 2, color: ink),
                          )
                        : Icon(icon, size: 14, color: tint),
                  ),
                ),
                const SizedBox(width: 9),
                Expanded(
                  child: Text(
                    title,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(
                      color: tint,
                      fontSize: 13,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                ),
                if (detail != null) ...[
                  const SizedBox(width: 6),
                  Text(
                    detail,
                    maxLines: 1,
                    style: TextStyle(
                      color: ink.withValues(alpha: 0.7),
                      fontSize: 11,
                      fontWeight: FontWeight.w500,
                    ),
                  ),
                ],
              ],
            ),
          ),
        );
      },
    );
  }
}
