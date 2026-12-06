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

  bool _listening = false;

  void start() {
    if (_listening) return;
    _listening = true;
    HardwareKeyboard.instance.addHandler(_onKey);
  }

  bool _onKey(KeyEvent event) {
    if (event is KeyDownEvent) touch();
    // Seen, never taken: the screens act on the key as usual.
    return false;
  }

  /// A press, or the app coming to the front.
  void touch() {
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
