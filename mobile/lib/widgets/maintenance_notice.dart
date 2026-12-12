import 'dart:async';

import 'package:flutter/material.dart';
import 'package:radio_crestin/services/api_maintenance.dart';

/// Says that the servers are in maintenance, for as long as the API does
/// ([ApiMaintenance]): it grows in above the station list when the API
/// answers with its maintenance page and shrinks away at its first normal
/// answer.
///
/// Calm on purpose: the stations still play, from their own servers. It
/// only explains why their songs, listeners and reviews are missing.
class MaintenanceNoticeSlot extends StatefulWidget {
  const MaintenanceNoticeSlot({super.key, this.margin = _defaultMargin});

  /// Around the card, so that it lines up with what is under it.
  final EdgeInsets margin;

  static const _defaultMargin = EdgeInsets.fromLTRB(16, 12, 16, 4);

  @override
  State<MaintenanceNoticeSlot> createState() => _MaintenanceNoticeSlotState();
}

class _MaintenanceNoticeSlotState extends State<MaintenanceNoticeSlot> {
  MaintenanceNotice? _notice = ApiMaintenance.instance.notice.value;
  late final StreamSubscription<MaintenanceNotice?> _subscription;

  @override
  void initState() {
    super.initState();
    _subscription = ApiMaintenance.instance.notice.stream.listen((notice) {
      if (mounted && notice != _notice) setState(() => _notice = notice);
    });
  }

  @override
  void dispose() {
    _subscription.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final notice = _notice;
    return AnimatedSize(
      duration: const Duration(milliseconds: 300),
      curve: Curves.easeInOut,
      alignment: Alignment.topCenter,
      child: AnimatedSwitcher(
        duration: const Duration(milliseconds: 250),
        child: notice == null
            ? const SizedBox(
                key: ValueKey('no-maintenance'), width: double.infinity)
            : MaintenanceNoticeCard(
                key: const ValueKey('maintenance'),
                text: notice.text(),
                margin: widget.margin,
              ),
      ),
    );
  }
}

/// The maintenance notice itself: the API's own words, and what it means
/// for the listener.
class MaintenanceNoticeCard extends StatelessWidget {
  const MaintenanceNoticeCard({
    super.key,
    required this.text,
    this.margin = EdgeInsets.zero,
  });

  /// The maintenance page's text (see [MaintenanceNotice.text]).
  final String text;
  final EdgeInsets margin;

  /// What still works, and what comes back after.
  static const detail = 'Posturile se aud în continuare. Melodiile, '
      'istoricul și recenziile revin după mentenanță.';

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final accent = isDark ? const Color(0xFF90CAF9) : const Color(0xFF1565C0);
    return Semantics(
      container: true,
      liveRegion: true,
      child: Container(
        margin: margin,
        padding: const EdgeInsets.fromLTRB(16, 14, 16, 14),
        decoration: BoxDecoration(
          color: isDark ? const Color(0xFF1A2332) : const Color(0xFFEEF4FB),
          borderRadius: BorderRadius.circular(16),
          border: Border.all(
            color: isDark
                ? Colors.white.withValues(alpha: 0.08)
                : accent.withValues(alpha: 0.15),
          ),
        ),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Padding(
              padding: const EdgeInsets.only(top: 1),
              child: Icon(Icons.construction_rounded, size: 22, color: accent),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    text,
                    style: TextStyle(
                      fontSize: 14,
                      fontWeight: FontWeight.w600,
                      height: 1.4,
                      color: scheme.onSurface,
                    ),
                  ),
                  const SizedBox(height: 4),
                  Text(
                    detail,
                    style: TextStyle(
                      fontSize: 13,
                      height: 1.45,
                      color: scheme.onSurface.withValues(alpha: 0.7),
                    ),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}
