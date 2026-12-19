import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';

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
    // Before the focus: a key a wake takes reaches no control. (What a
    // keyboard handler returns doesn't keep a key from the focus.)
    FocusManager.instance
      ..removeEarlyKeyEventHandler(_takeAfterWake)
      ..addEarlyKeyEventHandler(_takeAfterWake);
  }

  /// The last key pressed.
  LogicalKeyboardKey? lastKey;

  /// Whether the last key pressed was Back: on a resting screen it leaves
  /// the app instead of waking it.
  bool get lastKeyWasBack =>
      lastKey == LogicalKeyboardKey.goBack ||
      lastKey == LogicalKeyboardKey.escape;

  /// Whether the last key pressed acts on what plays: on a resting
  /// screen it does so without waking it.
  bool get lastKeyActsWhileResting => restingKeys.contains(lastKey);

  /// Play/Pause, Play, Pause and Stop; next and previous, and the channel
  /// keys, which change the station: the resting screen shows the new one.
  static final restingKeys = {
    LogicalKeyboardKey.mediaPlayPause,
    LogicalKeyboardKey.mediaPlay,
    LogicalKeyboardKey.mediaPause,
    LogicalKeyboardKey.mediaStop,
    LogicalKeyboardKey.mediaTrackNext,
    LogicalKeyboardKey.mediaTrackPrevious,
    LogicalKeyboardKey.channelUp,
    LogicalKeyboardKey.channelDown,
  };

  /// For a moment after a wake every key only finishes the waking, as on
  /// Apple TV: a second press of the same gesture must not act on the
  /// button the focus went back to.
  static const _wakeSettles = Duration(milliseconds: 500);
  DateTime _settlesAt = DateTime(0);

  /// Keys whose press was taken by a wake: their repeats and their release
  /// are taken too, whenever they come.
  final _taken = <LogicalKeyboardKey>{};

  bool _takes(LogicalKeyboardKey key) =>
      _taken.contains(key) || DateTime.now().isBefore(_settlesAt);

  bool _onKey(KeyEvent event) {
    final key = event.logicalKey;
    if (event is KeyDownEvent && !_takes(key)) _noteActivity(key: key);
    // Seen, never taken here: [_takeAfterWake] keeps a key from the focus.
    return false;
  }

  /// The press that woke a screen, the presses of the next half second,
  /// and their repeats and releases: taken before any control sees them.
  KeyEventResult _takeAfterWake(KeyEvent event) {
    final key = event.logicalKey;
    if (event is KeyUpEvent) {
      return _taken.remove(key)
          ? KeyEventResult.handled
          : KeyEventResult.ignored;
    }
    if (!_takes(key)) return KeyEventResult.ignored;
    _taken.add(key);
    return KeyEventResult.handled;
  }

  /// The app coming to the front, or anything else that counts as a press
  /// without a key.
  void touch() => _noteActivity(key: null);

  /// The focus moved: the listener is browsing, whatever key moved it.
  /// No key of its own, so a rest after a tune-in or a wake's key memory
  /// is left as it is.
  void focusMoved() => _noteActivity(key: null);

  void _noteActivity({required LogicalKeyboardKey? key}) {
    lastKey = key;
    lastActivity = DateTime.now();
    notifyListeners();
  }

  /// An idle screen gave way to a press, which it took: the keys of the
  /// next half second only finish the waking.
  void woke() {
    final now = DateTime.now();
    _lastWake = now;
    _settlesAt = now.add(_wakeSettles);
    final key = lastKey;
    if (key != null) _taken.add(key);
  }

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
