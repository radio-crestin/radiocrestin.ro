import 'package:flutter/material.dart';

import '../theme.dart';

/// The colors of the settings page's grouped cards, in the current theme.
class GroupedColors {
  GroupedColors.of(BuildContext context)
      : dark = Theme.of(context).brightness == Brightness.dark;

  final bool dark;

  Color get card => dark ? AppColors.groupedCardDark : AppColors.groupedCard;
  Color get text => dark ? AppColors.groupedTextDark : AppColors.groupedText;
  Color get secondary => dark
      ? AppColors.groupedTextSecondaryDark
      : AppColors.groupedTextSecondary;
  Color get divider =>
      dark ? AppColors.groupedDividerDark : AppColors.groupedDivider;
  Color get action =>
      dark ? AppColors.groupedAction : AppColors.groupedActionOnLight;
}

/// One choice of a [GroupedChoiceCard].
typedef GroupedChoice<T> = ({T value, String label, String detail});

/// A setting's choices on a grouped card, one row each, the chosen one
/// checked, as iOS Settings lists them.
class GroupedChoiceCard<T> extends StatelessWidget {
  const GroupedChoiceCard({
    super.key,
    required this.choices,
    required this.selected,
    required this.onChoose,
  });

  final List<GroupedChoice<T>> choices;
  final T selected;
  final ValueChanged<T> onChoose;

  @override
  Widget build(BuildContext context) {
    final colors = GroupedColors.of(context);
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 12, 16, 0),
      child: Material(
        color: colors.card,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
        clipBehavior: Clip.antiAlias,
        child: Column(
          children: [
            for (final (index, choice) in choices.indexed) ...[
              _ChoiceRow(
                label: choice.label,
                detail: choice.detail,
                isSelected: choice.value == selected,
                onTap: () => onChoose(choice.value),
              ),
              if (index < choices.length - 1)
                Divider(
                  height: 0.5,
                  thickness: 0.5,
                  indent: 16,
                  color: colors.divider,
                ),
            ],
          ],
        ),
      ),
    );
  }
}

class _ChoiceRow extends StatelessWidget {
  const _ChoiceRow({
    required this.label,
    required this.detail,
    required this.isSelected,
    required this.onTap,
  });

  final String label;
  final String detail;
  final bool isSelected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final colors = GroupedColors.of(context);
    return Semantics(
      selected: isSelected,
      inMutuallyExclusiveGroup: true,
      child: InkWell(
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 12),
          child: Row(
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(label,
                        style: TextStyle(fontSize: 16, color: colors.text)),
                    const SizedBox(height: 2),
                    Text(detail,
                        style:
                            TextStyle(fontSize: 13, color: colors.secondary)),
                  ],
                ),
              ),
              AnimatedOpacity(
                opacity: isSelected ? 1 : 0,
                duration: const Duration(milliseconds: 150),
                child: Icon(Icons.check_rounded, color: colors.action),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// A line of grey text under a card; a new text fades in.
class GroupedNote extends StatelessWidget {
  const GroupedNote({super.key, required this.text});

  final String text;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.fromLTRB(32, 8, 32, 8),
      child: AnimatedSwitcher(
        duration: const Duration(milliseconds: 250),
        child: Text(
          text,
          key: ValueKey(text),
          style: TextStyle(
            fontSize: 13,
            height: 1.4,
            color: GroupedColors.of(context).secondary,
          ),
        ),
      ),
    );
  }
}

/// A list's title in capitals, with "Arată toate" on its right, which is
/// off while [onShowAll] is null.
class GroupedListHeader extends StatelessWidget {
  const GroupedListHeader({
    super.key,
    required this.title,
    required this.onShowAll,
  });

  final String title;
  final VoidCallback? onShowAll;

  @override
  Widget build(BuildContext context) {
    final colors = GroupedColors.of(context);
    return Row(
      children: [
        Expanded(
          child: Padding(
            padding: const EdgeInsets.only(left: 16),
            child: Text(
              title.toUpperCase(),
              style: TextStyle(
                fontSize: 13,
                letterSpacing: 0.3,
                color: colors.secondary,
              ),
            ),
          ),
        ),
        TextButton(
          onPressed: onShowAll,
          style: TextButton.styleFrom(foregroundColor: colors.action),
          child: const Text('Arată toate'),
        ),
      ],
    );
  }
}

/// A row of a grouped card with a switch: [leading], [title], and the
/// switch, rows joining into one card rounded at its ends.
class GroupedSwitchRow extends StatelessWidget {
  const GroupedSwitchRow({
    super.key,
    required this.title,
    required this.isOn,
    required this.isFirst,
    required this.isLast,
    required this.onChanged,
    this.leading,
    this.subtitle,
  });

  final String title;
  final String? subtitle;
  final Widget? leading;
  final bool isOn;
  final bool isFirst;
  final bool isLast;
  final ValueChanged<bool> onChanged;

  @override
  Widget build(BuildContext context) {
    final colors = GroupedColors.of(context);
    const radius = Radius.circular(16);
    final leading = this.leading;
    final subtitle = this.subtitle;
    return Material(
      color: colors.card,
      borderRadius: BorderRadius.vertical(
        top: isFirst ? radius : Radius.zero,
        bottom: isLast ? radius : Radius.zero,
      ),
      clipBehavior: Clip.antiAlias,
      child: Column(
        children: [
          InkWell(
            onTap: () => onChanged(!isOn),
            child: Padding(
              padding: const EdgeInsets.fromLTRB(12, 8, 12, 8),
              child: Row(
                children: [
                  if (leading != null) ...[
                    AnimatedOpacity(
                      opacity: isOn ? 1 : 0.45,
                      duration: const Duration(milliseconds: 150),
                      child: leading,
                    ),
                    const SizedBox(width: 12),
                  ] else
                    const SizedBox(width: 4),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          title,
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            fontSize: 16,
                            color: isOn ? colors.text : colors.secondary,
                          ),
                        ),
                        if (subtitle != null)
                          Text(subtitle,
                              style: TextStyle(
                                  fontSize: 12, color: colors.secondary)),
                      ],
                    ),
                  ),
                  const SizedBox(width: 8),
                  Switch.adaptive(
                    value: isOn,
                    onChanged: onChanged,
                    activeTrackColor: colors.dark
                        ? const Color(0xff48a868)
                        : const Color(0xff34c759),
                  ),
                ],
              ),
            ),
          ),
          if (!isLast)
            Padding(
              padding: EdgeInsets.only(left: leading == null ? 16 : 68),
              child: Divider(
                height: 0.5,
                thickness: 0.5,
                color: colors.divider,
              ),
            ),
        ],
      ),
    );
  }
}
