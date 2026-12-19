import 'package:flutter/material.dart';

import '../tv_theme.dart';
import '../widgets/tv_focusable.dart';

/// Settings' rows under their group's title, with a note under them, as
/// Apple TV's Settings groups them: on the page and in a section's modal.
class TvSettingsGroup extends StatelessWidget {
  const TvSettingsGroup(this.title,
      {super.key, required this.rows, this.footer});

  final String title;
  final List<Widget> rows;
  final String? footer;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 22),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Padding(
            padding: const EdgeInsets.only(left: 10, bottom: 6),
            child: Text(title,
                style: const TextStyle(
                    color: TvColors.textSecondary,
                    fontSize: 13,
                    fontWeight: FontWeight.w600)),
          ),
          ...rows,
          if (footer != null)
            Padding(
              padding: const EdgeInsets.fromLTRB(10, 2, 10, 0),
              child: Text(footer!,
                  style: const TextStyle(
                      color: TvColors.textTertiary, fontSize: 10.5)),
            ),
        ],
      ),
    );
  }
}

/// A filled row: its icon, its name, its value and a chevron; white with
/// dark words in focus.
class TvSettingsRow extends StatelessWidget {
  const TvSettingsRow(
    this.title,
    this.icon,
    this.value, {
    super.key,
    required this.onPressed,
    this.autofocus = false,
    this.showsChevron = true,
  });

  final String title;
  final IconData icon;
  final String value;
  final VoidCallback onPressed;
  final bool autofocus;
  final bool showsChevron;

  @override
  Widget build(BuildContext context) {
    return TvFocusable(
      autofocus: autofocus,
      onSelect: onPressed,
      scrollIntoView: true,
      semanticLabel: '$title, $value',
      builder: (context, focused, _) {
        final ink = focused ? const Color(0xFF1C1C1E) : Colors.white;
        final faint = ink.withValues(alpha: 0.6);
        return Padding(
          padding: const EdgeInsets.only(bottom: 6),
          child: AnimatedScale(
            scale: focused ? 1.02 : 1,
            duration: TvLook.focusChange,
            child: AnimatedContainer(
              duration: TvLook.focusChange,
              height: 40,
              padding: const EdgeInsets.symmetric(horizontal: 12),
              decoration: BoxDecoration(
                color: focused ? Colors.white : const Color(0x1AFFFFFF),
                borderRadius: BorderRadius.circular(8),
                boxShadow: focused
                    ? const [
                        BoxShadow(
                            color: Color(0x66000000),
                            blurRadius: 12,
                            offset: Offset(0, 5)),
                      ]
                    : null,
              ),
              child: Row(
                children: [
                  SizedBox(width: 26, child: Icon(icon, size: 17, color: ink)),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Text(title,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(
                            color: ink,
                            fontSize: 14,
                            fontWeight: FontWeight.w500)),
                  ),
                  Text(value, style: TextStyle(color: faint, fontSize: 13)),
                  const SizedBox(width: 6),
                  Opacity(
                    opacity: showsChevron ? 1 : 0,
                    child: Icon(Icons.chevron_right_rounded,
                        size: 18, color: faint),
                  ),
                ],
              ),
            ),
          ),
        );
      },
    );
  }
}
