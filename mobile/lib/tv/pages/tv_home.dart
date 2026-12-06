import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../home/tv_home_screen.dart';

/// The Android TV home page: [TvHomeScreen] and what Back does on it.
///
/// As on Apple TV, Back first undoes what the screen can (a favorite
/// being moved, a lower row: back to the top); at the top it leaves the
/// app, and the station keeps playing in the background.
class TvHome extends StatefulWidget {
  const TvHome({
    super.key,
    required this.onOpenNowPlaying,
    required this.onOpenSettings,
    this.initialFocusKey,
    this.onFocusKey,
  });

  final VoidCallback onOpenNowPlaying;
  final VoidCallback onOpenSettings;

  /// Where the focus lands on mount, so coming back from the player keeps
  /// the listener's place.
  final String? initialFocusKey;

  /// Reports where the focus is, to be given back as [initialFocusKey].
  final ValueChanged<String>? onFocusKey;

  @override
  State<TvHome> createState() => _TvHomeState();
}

class _TvHomeState extends State<TvHome> {
  final _screen = GlobalKey<TvHomeScreenState>();

  void _back() {
    if (_screen.currentState?.handleBack() ?? false) return;
    SystemNavigator.pop();
  }

  @override
  Widget build(BuildContext context) {
    return PopScope(
      canPop: false,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop) _back();
      },
      child: TvHomeScreen(
        key: _screen,
        onOpenPlayer: widget.onOpenNowPlaying,
        onOpenSettings: widget.onOpenSettings,
        initialFocusKey: widget.initialFocusKey,
        onFocusKey: widget.onFocusKey,
      ),
    );
  }
}
