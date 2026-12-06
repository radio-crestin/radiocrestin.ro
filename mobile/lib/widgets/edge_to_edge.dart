import 'dart:async';
import 'dart:io' show Platform;

import 'package:device_info_plus/device_info_plus.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

/// Lays the app out behind Android's navigation bar, the way iOS lays it
/// out behind the home indicator.
///
/// Android 15 and later do this on their own. Before them the bar was a
/// black band under the app, which reported no bottom inset, so the bottom
/// sheets' last row sat right on top of it. Flutter can switch it on from
/// Android 10 (API 29); on Android 8 and 9 the bar stays as it was.
abstract final class EdgeToEdge {
  static bool _enabled = false;
  static AppLifecycleListener? _lifecycle;

  /// Whether the activity showing the app may lack the mode: until Flutter
  /// answers a call, and again once the activity is gone.
  static bool _pending = false;

  /// Completes at Flutter's first answer.
  static final _answered = Completer<void>();

  /// How long [enable] waits for the window to switch, so the first frame
  /// already has the navigation bar's inset. With a screen, Flutter answers
  /// in milliseconds.
  static const _answerTimeout = Duration(seconds: 2);

  /// Whether the app is drawn behind the navigation bar.
  static bool get enabled => _enabled;

  @visibleForTesting
  static set enabledForTesting(bool value) => _enabled = value;

  /// Switches it on. Call once, before `runApp`.
  ///
  /// The mode belongs to the activity, and Flutter drops the call without
  /// an answer while no activity shows the app: a launch without a screen
  /// (Bluetooth or Android Auto browsing the stations, the system's media
  /// controls) waited for it forever, and the app opened after it stayed on
  /// its splash. So the wait is bounded, and the mode is set again when an
  /// activity first shows the app: after such a launch, or after Android
  /// destroyed the last one. Only then: on any other return to the front
  /// Flutter restores the activity's mode itself, and setting it again
  /// would drop a full-screen video's immersive mode.
  static Future<void> enable() async {
    if (!Platform.isAndroid) return;
    try {
      final info = await DeviceInfoPlugin().androidInfo;
      if (info.version.sdkInt < 29) return;
    } catch (e) {
      debugPrint('Edge-to-edge setup failed: $e');
      return;
    }
    _enabled = true;
    _pending = true;
    _lifecycle ??= AppLifecycleListener(
      onDetach: () => _pending = true,
      onResume: () {
        if (_pending) unawaited(_apply());
      },
    );
    unawaited(_apply());
    await _answered.future.timeout(_answerTimeout, onTimeout: () {});
  }

  static Future<void> _apply() async {
    try {
      await SystemChrome.setEnabledSystemUIMode(SystemUiMode.edgeToEdge);
      _pending = false;
    } catch (e) {
      debugPrint('Edge-to-edge setup failed: $e');
    }
    if (!_answered.isCompleted) _answered.complete();
  }
}

/// Keeps the navigation bar see-through over the app once [EdgeToEdge] is
/// on, with buttons that read on the theme's background.
///
/// Every surface that reaches the bottom of the screen follows the theme:
/// the pages, the strip under the mini player, the player's backdrop and
/// the bottom sheets. So one style for the whole app is enough, and no
/// system scrim is needed to keep the buttons visible.
///
/// The status bar takes the app bar's style, as every page header does, so
/// changing pages never changes the style. Each change relaid out the
/// window on Android 10 and earlier, ~40 ms on the main thread (moto g7
/// plus), which also draws Flutter's frames.
class EdgeToEdgeNavigationBar extends StatelessWidget {
  const EdgeToEdgeNavigationBar({super.key, required this.child});

  final Widget child;

  @override
  Widget build(BuildContext context) {
    if (!EdgeToEdge.enabled) return child;
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final statusBar =
        theme.appBarTheme.systemOverlayStyle ?? const SystemUiOverlayStyle();
    return AnnotatedRegion<SystemUiOverlayStyle>(
      value: statusBar.copyWith(
        systemNavigationBarColor: Colors.transparent,
        systemNavigationBarDividerColor: Colors.transparent,
        systemNavigationBarIconBrightness:
            isDark ? Brightness.light : Brightness.dark,
        systemNavigationBarContrastEnforced: false,
      ),
      child: child,
    );
  }
}
