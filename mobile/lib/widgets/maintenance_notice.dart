import 'dart:async';

import 'package:flutter/material.dart';
import 'package:radio_crestin/services/api_maintenance.dart';

/// The maintenance notification above the station list: it grows in when
/// the API answers with its maintenance page, and shrinks away at its first
/// normal answer, or when the listener closes it (for the rest of this
/// maintenance, see [ApiMaintenance.closeNotice]).
///
/// Calm on purpose: the stations still play, from their own servers.
class MaintenanceNoticeSlot extends StatefulWidget {
  const MaintenanceNoticeSlot({super.key, this.margin = _defaultMargin});

  /// Around the notification, so that it lines up with what is under it.
  final EdgeInsets margin;

  static const _defaultMargin = EdgeInsets.fromLTRB(16, 12, 16, 4);

  @override
  State<MaintenanceNoticeSlot> createState() => _MaintenanceNoticeSlotState();
}

class _MaintenanceNoticeSlotState extends State<MaintenanceNoticeSlot> {
  bool _shown = ApiMaintenance.instance.noticeShown.value;
  late final StreamSubscription<bool> _subscription;

  @override
  void initState() {
    super.initState();
    _subscription = ApiMaintenance.instance.noticeShown.stream.listen((shown) {
      if (mounted && shown != _shown) setState(() => _shown = shown);
    });
  }

  @override
  void dispose() {
    _subscription.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return AnimatedSize(
      duration: const Duration(milliseconds: 300),
      curve: Curves.easeInOut,
      alignment: Alignment.topCenter,
      child: AnimatedSwitcher(
        duration: const Duration(milliseconds: 250),
        child: _shown
            ? MaintenanceNoticeCard(
                key: const ValueKey('maintenance'),
                margin: widget.margin,
                onClose: ApiMaintenance.instance.closeNotice,
              )
            : const SizedBox(
                key: ValueKey('no-maintenance'),
                width: double.infinity,
              ),
      ),
    );
  }
}

/// The maintenance notification itself: an icon, the app's title and body
/// for it ([MaintenanceCopy]), and a close button.
class MaintenanceNoticeCard extends StatelessWidget {
  const MaintenanceNoticeCard({
    super.key,
    required this.onClose,
    this.margin = EdgeInsets.zero,
  });

  final VoidCallback onClose;
  final EdgeInsets margin;

  /// The close button's touch area, as Material asks.
  static const double _closeTarget = 48;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final accent = isDark ? const Color(0xFF90CAF9) : const Color(0xFF1565C0);
    return Container(
      margin: margin,
      decoration: BoxDecoration(
        color: isDark ? const Color(0xFF1A2332) : const Color(0xFFEEF4FB),
        borderRadius: BorderRadius.circular(16),
        border: Border.all(
          color: isDark
              ? Colors.white.withValues(alpha: 0.08)
              : accent.withValues(alpha: 0.15),
        ),
      ),
      child: Stack(
        children: [
          Semantics(
            container: true,
            liveRegion: true,
            child: Padding(
              padding: const EdgeInsets.fromLTRB(16, 14, 16, 14),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Padding(
                    padding: const EdgeInsets.only(top: 1),
                    child: Icon(Icons.construction_rounded,
                        size: 22, color: accent),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        // Only the title shares the top edge with the close
                        // button, so only it leaves room for it.
                        Padding(
                          padding: const EdgeInsets.only(right: 28),
                          child: Text(
                            MaintenanceCopy.title,
                            style: TextStyle(
                              fontSize: 15,
                              fontWeight: FontWeight.w700,
                              height: 1.35,
                              color: scheme.onSurface,
                            ),
                          ),
                        ),
                        const SizedBox(height: 4),
                        Text(
                          MaintenanceCopy.body,
                          style: TextStyle(
                            fontSize: 13.5,
                            height: 1.45,
                            color: scheme.onSurface.withValues(alpha: 0.75),
                          ),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
          ),
          Positioned(
            top: 0,
            right: 0,
            child: _CloseButton(onClose: onClose, target: _closeTarget),
          ),
        ],
      ),
    );
  }
}

/// A small X whose touch area reaches the corner all around it.
class _CloseButton extends StatelessWidget {
  const _CloseButton({required this.onClose, required this.target});

  final VoidCallback onClose;
  final double target;

  @override
  Widget build(BuildContext context) {
    final onSurface = Theme.of(context).colorScheme.onSurface;
    return Tooltip(
      message: 'Închide',
      child: Material(
        type: MaterialType.transparency,
        child: InkWell(
          key: const ValueKey('maintenance-close'),
          onTap: onClose,
          customBorder: const CircleBorder(),
          child: SizedBox.square(
            dimension: target,
            child: Icon(
              Icons.close_rounded,
              size: 18,
              color: onSurface.withValues(alpha: 0.5),
            ),
          ),
        ),
      ),
    );
  }
}
