import 'package:flutter/material.dart';

import '../tv_theme.dart';
import 'tv_focusable.dart';
import 'tv_sheet.dart';

/// One choice of a [showTvMenu].
class TvMenuItem {
  const TvMenuItem({
    required this.label,
    required this.icon,
    required this.onSelect,
    this.isChecked = false,
  });

  final String label;
  final IconData icon;

  /// A checkmark at the end: the choice made, a setting on.
  final bool isChecked;

  /// Runs after the menu closed.
  final VoidCallback onSelect;
}

/// Opens a small menu over the screen, as holding a card does on Apple TV:
/// a title, its [items], and "Gata" across it last, as Apple TV's sheets
/// end. The first item has the focus; Back closes it too.
Future<void> showTvMenu(
  BuildContext context, {
  required String title,
  required List<TvMenuItem> items,
}) async {
  final chosen = await showGeneralDialog<TvMenuItem>(
    context: context,
    barrierDismissible: true,
    barrierLabel: 'Închide',
    barrierColor: const Color(0x99000000),
    transitionDuration: const Duration(milliseconds: 180),
    // Only the small panel scales and fades: the dim behind it is a plain
    // colour, never a layer over the screen.
    transitionBuilder: (context, animation, _, child) {
      final curved =
          CurvedAnimation(parent: animation, curve: Curves.easeOutCubic);
      return FadeTransition(
        opacity: curved,
        child: ScaleTransition(
          scale: Tween(begin: 0.94, end: 1.0).animate(curved),
          child: child,
        ),
      );
    },
    pageBuilder: (context, _, __) => _TvMenu(title: title, items: items),
  );
  chosen?.onSelect();
}

class _TvMenu extends StatelessWidget {
  const _TvMenu({required this.title, required this.items});

  final String title;
  final List<TvMenuItem> items;

  @override
  Widget build(BuildContext context) {
    return Center(
      child: Container(
        width: 300,
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(
          color: const Color(0xF21C1C1E),
          borderRadius: BorderRadius.circular(16),
          boxShadow: const [
            BoxShadow(color: Color(0x80000000), blurRadius: 30),
          ],
        ),
        child: Material(
          type: MaterialType.transparency,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Padding(
                padding: const EdgeInsets.fromLTRB(10, 4, 10, 10),
                child: Text(
                  title,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                    color: TvColors.textSecondary,
                    fontSize: 13,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ),
              for (final (i, item) in items.indexed)
                _Row(
                  item: item,
                  autofocus: i == 0,
                  onSelect: () => Navigator.of(context).pop(item),
                ),
              const SizedBox(height: 10),
              TvDoneButton(
                fillsWidth: true,
                onPressed: () => Navigator.of(context).pop(),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _Row extends StatelessWidget {
  const _Row({
    required this.item,
    required this.autofocus,
    required this.onSelect,
  });

  final TvMenuItem item;
  final bool autofocus;
  final VoidCallback onSelect;

  @override
  Widget build(BuildContext context) {
    return TvFocusable(
      autofocus: autofocus,
      onSelect: onSelect,
      semanticLabel: item.label,
      builder: (context, focused, _) {
        final color = focused ? const Color(0xFF1C1C1E) : Colors.white;
        return AnimatedContainer(
          duration: const Duration(milliseconds: 150),
          height: 40,
          padding: const EdgeInsets.symmetric(horizontal: 12),
          decoration: BoxDecoration(
            color: focused ? Colors.white : Colors.transparent,
            borderRadius: BorderRadius.circular(10),
          ),
          child: Row(
            children: [
              Icon(item.icon, size: 18, color: color),
              const SizedBox(width: 12),
              Expanded(
                child: Text(
                  item.label,
                  style: TextStyle(
                    color: color,
                    fontSize: 14,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ),
              if (item.isChecked)
                Icon(Icons.check_rounded, size: 18, color: color),
            ],
          ),
        );
      },
    );
  }
}
