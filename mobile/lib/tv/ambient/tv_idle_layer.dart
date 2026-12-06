import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'tv_activity.dart';
import 'tv_ambient_settings.dart';
import 'tv_resting_screens.dart';

/// What the screen rests into.
enum TvRest { none, picture, verse, chromeHidden }

/// What decides when the screen rests, read at every check.
class TvIdleInputs {
  const TvIdleInputs({
    required this.hasPlayed,
    required this.isPlaying,
    required this.isVideo,
    required this.onRows,
    required this.nowPlaying,
  });

  /// Something played since the app opened: the verse waits for none.
  final bool hasPlayed;
  final bool isPlaying;

  /// A video or a TV plays full screen: resting only hides the chrome.
  final bool isVideo;

  /// The focus is on the station rows, not the player.
  final bool onRows;
  final TvRestingNowPlaying? nowPlaying;
}

/// Rests the screen after a while without a press, as Apple TV's
/// `IdleOverlay`s, and lays the night modes over it (`NightCurtain`).
///
/// - Nothing played since the app opened: the verse of the day after
///   "Arată versetul" (5 min), else the picture after the screensaver's
///   time.
/// - Otherwise the picture, the clock and the station after "Pornește
///   după" (5 min), on every screen.
/// - A video or a TV rests after the same time by hiding everything but
///   the picture ([TvRest.chromeHidden]).
///
/// The picture fades in slowly (1.6 s). The first press only wakes it:
/// it goes back to the control that had the focus, and Back delivered
/// with that press does nothing else ([TvActivity.justWoke]). While it
/// shows, the TV's own screensaver is kept away, except after an hour
/// with nothing playing, when the TV may sleep as usual.
class TvIdleLayer extends StatefulWidget {
  const TvIdleLayer({
    super.key,
    required this.inputs,
    required this.restNow,
    required this.onRestChanged,
    required this.child,
  });

  final TvIdleInputs Function() inputs;

  /// Each new value shows the picture at once ("Ecran de repaus").
  final ValueListenable<int> restNow;
  final ValueChanged<TvRest> onRestChanged;
  final Widget child;

  @override
  State<TvIdleLayer> createState() => _TvIdleLayerState();
}

class _TvIdleLayerState extends State<TvIdleLayer>
    with SingleTickerProviderStateMixin {
  final _activity = TvActivity.instance;
  final _settings = TvAmbientSettings.instance;
  final _night = TvNightModes.instance;
  final _catcher = FocusNode(debugLabel: 'idle-wake');

  late final AnimationController _appear = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 1600),
    reverseDuration: const Duration(milliseconds: 500),
  );

  TvRest _rest = TvRest.none;
  FocusNode? _focusBefore;
  Timer? _due;
  Timer? _dim;
  bool _dimmed = false;

  static const _sleepAllowedAfter = Duration(hours: 1);
  static const _recheck = Duration(seconds: 15);

  @override
  void initState() {
    super.initState();
    _activity.addListener(_onActivity);
    _settings.addListener(_schedule);
    _night.addListener(_onNight);
    widget.restNow.addListener(_onRestNow);
    _schedule();
  }

  @override
  void dispose() {
    _activity.removeListener(_onActivity);
    _settings.removeListener(_schedule);
    _night.removeListener(_onNight);
    widget.restNow.removeListener(_onRestNow);
    _due?.cancel();
    _dim?.cancel();
    _appear.dispose();
    _catcher.dispose();
    unawaited(TvScreenOn.keep(false));
    super.dispose();
  }

  void _onNight() {
    _scheduleDim();
    if (_night.isAsleep) _catch();
    setState(() {});
  }

  void _onActivity() {
    // Back on a resting screen leaves the app (the page's Back does it):
    // the screen stays as it is, not woken for a moment on the way out.
    if (_rest != TvRest.none && _activity.lastKeyWasBack) return;
    final caught = _catching;
    if (caught) _activity.woke();
    _night.wake();
    if (_dimmed) setState(() => _dimmed = false);
    if (_rest != TvRest.none) _wake();
    if (caught) _release();
    _schedule();
  }

  /// Whether a press now only wakes the screen.
  bool get _catching => _catcher.hasFocus;

  /// Takes the focus, so the next press only wakes the screen.
  void _catch() {
    if (_catcher.hasFocus) return;
    _focusBefore = FocusManager.instance.primaryFocus;
    // The catcher mounts with this frame.
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) _catcher.requestFocus();
    });
  }

  /// Gives the focus back to the control that had it, once the press that
  /// woke the screen was delivered (to the catcher, which takes it).
  void _release() {
    final before = _focusBefore;
    _focusBefore = null;
    scheduleMicrotask(() {
      if (before != null && before.context != null) {
        before.requestFocus();
      }
    });
  }

  /// Rests at once: a video into itself alone, else the picture with the
  /// station and its song.
  void _onRestNow() => _show(
      widget.inputs().isVideo ? TvRest.chromeHidden : TvRest.picture);

  /// When the screen rests next, from the last press.
  void _schedule() {
    _due?.cancel();
    _scheduleDim();
    if (_rest != TvRest.none) return;
    final inputs = widget.inputs();
    final (rest, delay) = _restFor(inputs);
    if (rest == TvRest.none || delay <= Duration.zero) return;
    final left = _activity.lastActivity.add(delay).difference(DateTime.now());
    _due = Timer(left.isNegative ? Duration.zero : left, _restIfDue);
  }

  (TvRest, Duration) _restFor(TvIdleInputs inputs) {
    if (inputs.isVideo) {
      return (TvRest.chromeHidden, _settings.screensaverDelay);
    }
    if (!inputs.hasPlayed) {
      return _settings.verseDelay > Duration.zero
          ? (TvRest.verse, _settings.verseDelay)
          : (TvRest.picture, _settings.screensaverDelay);
    }
    // A radio rests after the screensaver's time, wherever the focus is.
    return (TvRest.picture, _settings.screensaverDelay);
  }

  void _restIfDue() {
    if (!mounted) return;
    // Not over a sheet or a menu: they rest with the screen under them.
    if (ModalRoute.of(context)?.isCurrent == false) {
      _due = Timer(_recheck, _restIfDue);
      return;
    }
    final (rest, _) = _restFor(widget.inputs());
    _show(rest);
  }

  void _show(TvRest rest) {
    if (rest == TvRest.none || !mounted) return;
    _due?.cancel();
    setState(() => _rest = rest);
    widget.onRestChanged(rest);
    // The first press only wakes the screen, the video's too, and the
    // focus comes back where it was.
    _catch();
    if (rest == TvRest.chromeHidden) return;
    _appear.forward(from: 0);
    _keepScreenOn();
  }

  void _wake() {
    final rest = _rest;
    _rest = TvRest.none;
    widget.onRestChanged(TvRest.none);
    unawaited(TvScreenOn.keep(false));
    if (rest == TvRest.chromeHidden) {
      setState(() {});
      return;
    }
    _appear.reverse().whenComplete(() {
      if (mounted) setState(() {});
    });
  }

  /// Keeps the screen on while resting, until an hour has gone without a
  /// press and with nothing playing.
  void _keepScreenOn() {
    unawaited(TvScreenOn.keep(true));
    Timer(_sleepAllowedAfter, () {
      if (!mounted || _rest == TvRest.none) return;
      if (!widget.inputs().isPlaying) unawaited(TvScreenOn.keep(false));
    });
  }

  void _scheduleDim() {
    _dim?.cancel();
    if (!_night.dimsScreen || _dimmed) return;
    final left = _activity.lastActivity
        .add(TvNightModes.dimDelay)
        .difference(DateTime.now());
    _dim = Timer(left.isNegative ? Duration.zero : left, _dimIfDue);
  }

  void _dimIfDue() {
    if (!mounted || !_night.dimsScreen) return;
    // Not under a page (the lyrics): it would take their focus.
    if (ModalRoute.of(context)?.isCurrent == false) {
      _dim = Timer(_recheck, _dimIfDue);
      return;
    }
    setState(() => _dimmed = true);
    _catch();
  }

  KeyEventResult _swallow(FocusNode node, KeyEvent event) {
    // The media keys still act; Back on a resting screen goes on to leave
    // the app; any other key only wakes the screen.
    if (_isMediaKey(event.logicalKey)) return KeyEventResult.ignored;
    final isBack = event.logicalKey == LogicalKeyboardKey.goBack ||
        event.logicalKey == LogicalKeyboardKey.escape;
    if (isBack && _rest != TvRest.none) return KeyEventResult.ignored;
    return KeyEventResult.handled;
  }

  static bool _isMediaKey(LogicalKeyboardKey key) => {
        LogicalKeyboardKey.mediaPlayPause,
        LogicalKeyboardKey.mediaPlay,
        LogicalKeyboardKey.mediaPause,
        LogicalKeyboardKey.mediaStop,
        LogicalKeyboardKey.mediaTrackNext,
        LogicalKeyboardKey.mediaTrackPrevious,
        LogicalKeyboardKey.mediaFastForward,
        LogicalKeyboardKey.mediaRewind,
      }.contains(key);

  @override
  Widget build(BuildContext context) {
    final showsOverlay =
        _rest == TvRest.picture || _rest == TvRest.verse || _appear.value > 0;
    final inputs = widget.inputs();
    return Stack(
      fit: StackFit.expand,
      children: [
        widget.child,
        if (showsOverlay)
          Focus(
            focusNode: _catcher,
            onKeyEvent: _swallow,
            child: _rest == TvRest.verse
                ? TvVerseScreen(appear: _appear)
                : TvRestingScreen(
                    appear: _appear, nowPlaying: inputs.nowPlaying),
          ),
        if (!showsOverlay &&
            (_dimmed || _night.isAsleep || _rest == TvRest.chromeHidden))
          Focus(
            focusNode: _catcher,
            onKeyEvent: _swallow,
            child: const SizedBox.expand(),
          ),
        IgnorePointer(
          child: _Curtain(night: _night, dimmed: _dimmed),
        ),
      ],
    );
  }
}

/// The night modes over everything: the darker screen after 10 s without
/// a press ("Ecran întunecat"), black once the sleep timer ran out. Plain
/// colours, painted, never a layer. It darkens slowly and brightens at
/// once. The night hours dim only the resting screens ([TvNightDim]).
class _Curtain extends StatelessWidget {
  const _Curtain({required this.night, required this.dimmed});

  final TvNightModes night;
  final bool dimmed;

  @override
  Widget build(BuildContext context) {
    final alpha = night.isAsleep
        ? 1.0
        : dimmed
            ? 0.8
            : 0.0;
    final brightens = alpha == 0;
    return TweenAnimationBuilder<double>(
      tween: Tween(end: alpha),
      duration: Duration(
          milliseconds: night.isAsleep
              ? 1200
              : brightens
                  ? 300
                  : 1600),
      curve: Curves.easeInOut,
      builder: (context, a, _) => a <= 0
          ? const SizedBox.shrink()
          : ColoredBox(color: Colors.black.withValues(alpha: a)),
    );
  }
}
