import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../home/tv_main_screen.dart';
import '../tv_youtube_auto_advance.dart';

/// The Android TV app's page: [TvMainScreen] and what Back does on it.
///
/// As on Apple TV, Back first undoes what the screen can (a press that
/// only woke the resting screen, a favorite being moved, the open rows:
/// back to the player); then it leaves the app, and the station keeps
/// playing in the background.
class TvHome extends StatefulWidget {
  const TvHome({
    super.key,
    required this.onOpenSettings,
    required this.youtubeCountdown,
    required this.linkPlayed,
  });

  final VoidCallback onOpenSettings;
  final ValueListenable<TvYoutubeCountdown?> youtubeCountdown;
  final Listenable linkPlayed;

  @override
  State<TvHome> createState() => _TvHomeState();
}

class _TvHomeState extends State<TvHome> {
  final _screen = GlobalKey<TvMainScreenState>();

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
      child: TvMainScreen(
        key: _screen,
        onOpenSettings: widget.onOpenSettings,
        youtubeCountdown: widget.youtubeCountdown,
        linkPlayed: widget.linkPlayed,
      ),
    );
  }
}
