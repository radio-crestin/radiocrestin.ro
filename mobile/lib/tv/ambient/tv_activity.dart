import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';

/// When the remote was last pressed, for the idle screens (Apple TV's
/// `ActivityMonitor`).
///
/// Every key press counts; so does opening the app, which starts the idle
/// times again.
class TvActivity extends ChangeNotifier {
  TvActivity._();

  static final instance = TvActivity._();

  DateTime lastActivity = DateTime.now();

  /// When an idle screen last gave way to a press: that press only woke
  /// the screen, so Back must not also leave it ([justWoke]).
  DateTime? _lastWake;

  /// Listens to the remote, once however often the shell mounts. Added
  /// again each time: the keyboard's handlers can be cleared under it (the
  /// e2e tests clear them between tests).
  void start() {
    HardwareKeyboard.instance
      ..removeHandler(_onKey)
      ..addHandler(_onKey);
  }

  /// The last key pressed.
  LogicalKeyboardKey? lastKey;

  /// Whether the last key pressed was Back: on a resting screen it leaves
  /// the app instead of waking it.
  bool get lastKeyWasBack =>
      lastKey == LogicalKeyboardKey.goBack ||
      lastKey == LogicalKeyboardKey.escape;

  bool _onKey(KeyEvent event) {
    if (event is KeyDownEvent) _noteActivity(key: event.logicalKey);
    // Seen, never taken: the screens act on the key as usual.
    return false;
  }

  /// The app coming to the front, or anything else that counts as a press
  /// without a key.
  void touch() => _noteActivity(key: null);

  void _noteActivity({required LogicalKeyboardKey? key}) {
    lastKey = key;
    lastActivity = DateTime.now();
    notifyListeners();
  }

  /// An idle screen gave way to a press.
  void woke() => _lastWake = DateTime.now();

  /// Whether a press just woke an idle screen: Back delivered with it
  /// should do nothing else.
  bool get justWoke {
    final wake = _lastWake;
    return wake != null &&
        DateTime.now().difference(wake) < const Duration(milliseconds: 600);
  }
}

/// Keeps the TV's screen on while the app's own resting screen shows, so
/// Android TV's screensaver doesn't cover it (`MainActivity`
/// `setKeepScreenOn`, FLAG_KEEP_SCREEN_ON).
abstract final class TvScreenOn {
  static const _channel = MethodChannel('com.radiocrestin.app');
  static bool? _on;

  static Future<void> keep(bool on) async {
    if (_on == on) return;
    _on = on;
    try {
      await _channel.invokeMethod('setKeepScreenOn', on);
    } catch (e) {
      debugPrint('TvScreenOn: $e');
    }
  }
}
