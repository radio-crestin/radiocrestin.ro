import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../widgets/snapshot_page_transitions.dart';
import '../tv_media_keys.dart';
import '../widgets/tv_focusable.dart';
import 'tv_activity.dart';
import 'tv_ambient_settings.dart';
import 'tv_resting_screens.dart';

/// What the screen rests into.
enum TvRest { none, picture, verse, chromeHidden }

/// What decides when the screen rests, read at every check.
class TvIdleInputs {
  const TvIdleInputs({
    required this.onPlayer,
    required this.isPlaying,
    required this.isVideo,
    this.afterTuneIn = false,
    required this.onRows,
    required this.nowPlaying,
  });

  /// The focus is on the player's buttons (not the corner, not the rows):
  /// a station that plays rests sooner ([TvIdleLayer.onPlayerDelay]).
  final bool onPlayer;
  final bool isPlaying;

  /// A video or a TV plays full screen: resting only hides the chrome.
  final bool isVideo;

  /// A card tuned a station in and nothing was pressed since: the screen
  /// rests sooner.
  final bool afterTuneIn;

  /// The focus is on the station rows, not the player.
  final bool onRows;
  final TvRestingNowPlaying? nowPlaying;
}

/// Rests the screen after a while without a press, as Apple TV's
/// `IdleOverlay`s, and lays the night modes over it (`NightCurtain`).
///
/// - While a station plays: the playing screen (the picture, the clock and
///   the station) after "Pornește după" (5 min), or after 10 s with the
///   focus on the player's buttons.
/// - A video or a TV rests after the same time by hiding everything but
///   the picture ([TvRest.chromeHidden]).
/// - While nothing plays, never the playing screen: the verse of the day
///   after "Arată versetul" (1 min). Paused while resting, the playing
///   screen stays, marked paused, until that time has passed since the
///   pause; then the verse takes its place.
///
/// It fades in slowly (2.4 s) and out softly (1 s). Play/Pause plays or
/// pauses under it, next, previous and the channel keys change the
/// station, and Play/Pause and the channel keys wake it after acting; any
/// press wakes it on the station page, play in focus ([onWoke]), and the
/// presses of the next half second do nothing ([TvActivity.woke]). On the
/// verse OK plays the station heard last instead ([onPlayLast]), whose
/// playing screen then takes the verse's place. While it shows, the
/// TV's own screensaver is kept away, except after an hour with nothing
/// playing, when the TV may sleep as usual.
class TvIdleLayer extends StatefulWidget {
  const TvIdleLayer({
    super.key,
    required this.inputs,
    required this.restNow,
    required this.playback,
    required this.onRestChanged,
    required this.onFocusGone,
    required this.onWoke,
    required this.onPlayLast,
    required this.child,
  });

  /// After a tune-in, or with the focus on the station page's buttons, a
  /// station rests after 5 s, as Apple TV's `RestDelay.onPlayer` (the
  /// user: "by default after 5s display it if the user is not moving the
  /// cursor and not interacting"); after "Pornește după" when that is
  /// shorter. The corner, its menu and the list keep "Pornește după".
  static const onPlayerRest = Duration(seconds: 5);

  /// [onPlayerRest]; the e2e harness lengthens it, so a test can wait on
  /// the page, and the tests of the rest put it back.
  static Duration onPlayerDelay = onPlayerRest;

  /// A video's page rests into the video alone after 3 s, after a
  /// tune-in or a press on its buttons (the user: "for videos, decrease the
  /// time displaying the media controls to 3s, for radio keep the default
  /// one").
  static const videoDelay = Duration(seconds: 3);

  final TvIdleInputs Function() inputs;

  /// Notifies when playing starts or stops ([TvIdleInputs.isPlaying]).
  final Listenable playback;

  /// Each new value shows the picture at once ("Ecran de redare").
  final ValueListenable<int> restNow;
  final ValueChanged<TvRest> onRestChanged;

  /// On a wake, the control that had the focus is gone (a playlist's line
  /// after a radio took its place): the page gives the focus elsewhere.
  final VoidCallback onFocusGone;

  /// A press woke the screen: the page shows what plays and gives the
  /// focus to its play button, true; false leaves the focus where it was.
  final bool Function() onWoke;

  /// OK on the verse: the station heard last ([TvIdleInputs.nowPlaying])
  /// plays, and the screen rests on.
  final VoidCallback onPlayLast;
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
    duration: const Duration(milliseconds: 2400),
    reverseDuration: const Duration(milliseconds: 1000),
  );

  TvRest _rest = TvRest.none;

  /// The resting screen that shows, kept while it fades out on a wake.
  TvRest _shown = TvRest.picture;
  FocusNode? _focusBefore;
  Timer? _due;

  /// The rest [_due] brings, and after how long without a press.
  (TvRest, Duration)? _scheduled;

  /// Playing as last seen, and when it last stopped (nothing played: since
  /// the app opened). Read when the layer comes ([initState]): read lazily,
  /// on the first change, it took that change's value and missed it.
  late bool _wasPlaying;
  DateTime _stoppedAt = DateTime.now();
  Timer? _verseDue;

  /// A video as last seen, and the wait before a resting video, gone, gives
  /// way to the playing screen ([_followVideo]).
  late bool _wasVideo;
  Timer? _videoGone;

  /// From one TV channel to the next the video stops for a moment: only a
  /// video gone this long is a radio's turn.
  static const _videoGoneAfter = Duration(seconds: 2);

  static const _sleepAllowedAfter = Duration(hours: 1);
  static const _recheck = Duration(seconds: 15);

  @override
  void initState() {
    super.initState();
    final inputs = widget.inputs();
    _wasPlaying = inputs.isPlaying;
    _wasVideo = inputs.isVideo;
    _activity.addListener(_onActivity);
    _settings.addListener(_schedule);
    // A move of the focus is the listener browsing (the delay also
    // depends on where the focus is), and a press moves the focus after it
    // was noted.
    FocusManager.instance.addListener(_onFocusMoved);
    _night.addListener(_onNight);
    widget.restNow.addListener(_onRestNow);
    widget.playback.addListener(_onPlayback);
    _schedule();
  }

  @override
  void dispose() {
    _activity.removeListener(_onActivity);
    _settings.removeListener(_schedule);
    FocusManager.instance.removeListener(_onFocusMoved);
    _night.removeListener(_onNight);
    widget.restNow.removeListener(_onRestNow);
    widget.playback.removeListener(_onPlayback);
    _due?.cancel();
    _verseDue?.cancel();
    _videoGone?.cancel();
    _appear.dispose();
    _catcher.dispose();
    unawaited(TvScreenOn.keep(false));
    super.dispose();
  }

  void _onNight() {
    if (_night.isAsleep) _catch();
    setState(() {});
  }

  /// Every move of the focus counts as a press (the user: "while i was
  /// browsing across buttons, the screen saver was enabled"), except
  /// while the screen rests: its catcher taking the focus is no press.
  void _onFocusMoved() {
    if (_rest != TvRest.none || _catching) {
      _schedule();
      return;
    }
    _activity.focusMoved();
  }

  void _onActivity() {
    // Play/Pause, next, previous and the channel keys act under it first
    // ([_swallow]). The app coming to the front is no press: a station
    // opened from the TV's home screen rests into its playing screen and
    // stays there.
    if (_rest != TvRest.none &&
        (_activity.lastKey == null || _activity.lastKeyActsWhileResting)) {
      return;
    }
    if (_playsLastOn(_activity.lastKey)) return;
    final caught = _catching;
    if (caught) _activity.woke();
    _wakeOnPage(caught: caught);
  }

  /// Wakes the screen on the station page, play in focus, as Apple TV's
  /// (with no station, the focus where it was).
  void _wakeOnPage({required bool caught}) {
    _night.wake();
    if (_rest != TvRest.none) _wake();
    if (caught) {
      if (widget.onWoke()) {
        _focusBefore = null;
      } else {
        _release();
      }
    }
    _schedule();
  }

  /// Whether a press now only wakes the screen.
  bool get _catching => _catcher.hasFocus;

  /// Whether [key] is OK on the verse with the station heard last on it
  /// ([TvVerseScreen]), which it plays. Not under the night's curtain: a
  /// press lifts it first.
  bool _playsLastOn(LogicalKeyboardKey? key) =>
      key != null &&
      TvFocusable.selectKeys.contains(key) &&
      _rest == TvRest.verse &&
      !_night.isAsleep &&
      widget.inputs().nowPlaying != null;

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
      if (before?.context?.mounted ?? false) {
        before!.requestFocus();
      } else if (mounted) {
        widget.onFocusGone();
      }
    });
  }

  /// Rests at once: a video into itself alone, else the picture with the
  /// station and its song.
  void _onRestNow() =>
      _show(widget.inputs().isVideo ? TvRest.chromeHidden : TvRest.picture);

  /// What plays changed: the rest due follows it (a video rests seconds
  /// after its tune-in, a radio's playing screen comes sooner than the
  /// verse), and a resting screen turns to the verse a while after a
  /// pause, or back from it on a play.
  ///
  /// The rest due is checked against what the timer waits for, not
  /// against the last change seen here: a focus move between a tune-in
  /// and its sound timed the verse's minute, and the sound coming changed
  /// nothing seen here.
  void _onPlayback() {
    _followVideo();
    final playing = widget.inputs().isPlaying;
    final playingChanged = playing != _wasPlaying;
    if (playingChanged) {
      _wasPlaying = playing;
      if (!playing) _stoppedAt = DateTime.now();
    }
    if (_rest == TvRest.none && _restFor(widget.inputs()) != _scheduled) {
      _schedule();
    }
    if (playingChanged) _scheduleVerse();
  }

  /// A channel key while resting turns a video into a radio or back: the
  /// resting screen turns with it, the video alone ([TvRest.chromeHidden])
  /// or the playing screen, with the station and its song.
  void _followVideo() {
    final video = widget.inputs().isVideo;
    if (video == _wasVideo) return;
    _wasVideo = video;
    _videoGone?.cancel();
    // From the verse too: its station, played there, is a video.
    if (video && (_rest == TvRest.picture || _rest == TvRest.verse)) {
      _rest = TvRest.chromeHidden;
      widget.onRestChanged(TvRest.chromeHidden);
      _verseDue?.cancel();
      unawaited(TvScreenOn.keep(false));
      _appear.reverse().whenComplete(() {
        if (!mounted) return;
        setState(() {});
        _keepCatching();
      });
      setState(() {});
    } else if (!video && _rest == TvRest.chromeHidden) {
      _videoGone = Timer(_videoGoneAfter, () {
        if (!mounted || widget.inputs().isVideo) return;
        if (_rest != TvRest.chromeHidden) return;
        _show(TvRest.picture);
        _keepCatching();
      });
    }
  }

  /// The catcher moved from one resting screen's catch to the other's,
  /// which drops the focus: it takes it back, so a press still only wakes.
  void _keepCatching() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted && _rest != TvRest.none) _catcher.requestFocus();
    });
  }

  /// While the playing screen rests paused: the verse once nothing has
  /// been pressed and nothing has played for "Arată versetul". Playing
  /// again on the verse brings the playing screen back.
  void _scheduleVerse() {
    _verseDue?.cancel();
    final inputs = widget.inputs();
    if (_rest == TvRest.verse && inputs.isPlaying && !inputs.isVideo) {
      _turnTo(TvRest.picture);
      return;
    }
    final delay = _settings.verseDelay;
    if (_rest != TvRest.picture || inputs.isPlaying) return;
    if (delay <= Duration.zero) return;
    final last = _activity.lastActivity;
    final since = last.isAfter(_stoppedAt) ? last : _stoppedAt;
    final left = since.add(delay).difference(DateTime.now());
    _verseDue = Timer(left.isNegative ? Duration.zero : left, () {
      if (!mounted || _rest != TvRest.picture) return;
      if (!widget.inputs().isPlaying) _turnTo(TvRest.verse);
    });
  }

  /// From one resting screen to the other.
  void _turnTo(TvRest rest) {
    setState(() => _rest = _shown = rest);
    widget.onRestChanged(rest);
  }

  /// When the screen rests next, from the last press.
  void _schedule() {
    _due?.cancel();
    _scheduled = null;
    if (_rest != TvRest.none) return;
    final (rest, delay) = _restFor(widget.inputs());
    _scheduled = (rest, delay);
    if (rest == TvRest.none || delay <= Duration.zero) return;
    final left = _activity.lastActivity.add(delay).difference(DateTime.now());
    _due = Timer(left.isNegative ? Duration.zero : left, _restIfDue);
  }

  (TvRest, Duration) _restFor(TvIdleInputs inputs) {
    final delay = _settings.screensaverDelay;
    Duration atMost(Duration soon) =>
        delay > Duration.zero && delay > soon ? soon : delay;
    if (inputs.isVideo) {
      final soon = inputs.afterTuneIn || inputs.onPlayer;
      return (
        TvRest.chromeHidden,
        soon ? atMost(TvIdleLayer.videoDelay) : delay,
      );
    }
    // Nothing plays: never the playing screen, the verse after its time.
    if (!inputs.isPlaying) return (TvRest.verse, _settings.verseDelay);
    // Just tuned in, or the page's buttons are all there is to see.
    final soon = inputs.afterTuneIn || inputs.onPlayer;
    return (
      TvRest.picture,
      soon ? atMost(TvIdleLayer.onPlayerDelay) : delay,
    );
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
    setState(() {
      _rest = rest;
      if (rest != TvRest.chromeHidden) _shown = rest;
    });
    widget.onRestChanged(rest);
    // The first press only wakes the screen, the video's too, and the
    // focus comes back where it was.
    _catch();
    if (rest == TvRest.chromeHidden) return;
    _appear.forward(from: 0);
    _keepScreenOn();
    _scheduleVerse();
  }

  void _wake() {
    _verseDue?.cancel();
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

  KeyEventResult _swallow(FocusNode node, KeyEvent event) {
    // Play/Pause (both ways), next, previous and the channel keys act
    // here, where the focus is, without waking the screen; the other media
    // keys still act; Back goes on to the page, which does nothing more
    // with the press that woke the screen ([TvActivity.justWoke]); OK on
    // the verse plays the station heard last; any other key only wakes the
    // screen.
    if (_playsLastOn(event.logicalKey)) {
      if (event is KeyDownEvent) widget.onPlayLast();
      return KeyEventResult.handled;
    }
    if (TvActivity.restingKeys.contains(event.logicalKey)) {
      final result = TvMediaKeys.handle(event);
      // The new station's page, or the paused one's, not the resting
      // screen (the user: "when switching between channels, display the
      // radio page, not the screensaver.. also when pausing or resuming
      // playback").
      if (event is KeyDownEvent &&
          _wakingMediaKeys.contains(event.logicalKey) &&
          _catching) {
        _activity.woke();
        _wakeOnPage(caught: true);
      }
      return result;
    }
    if (_isMediaKey(event.logicalKey)) return KeyEventResult.ignored;
    final isBack = event.logicalKey == LogicalKeyboardKey.goBack ||
        event.logicalKey == LogicalKeyboardKey.escape;
    if (isBack && _rest != TvRest.none) return KeyEventResult.ignored;
    return KeyEventResult.handled;
  }

  /// The resting keys that also wake the screen once they acted.
  static final _wakingMediaKeys = {
    LogicalKeyboardKey.mediaPlayPause,
    LogicalKeyboardKey.mediaPlay,
    LogicalKeyboardKey.mediaPause,
    LogicalKeyboardKey.channelUp,
    LogicalKeyboardKey.channelDown,
  };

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
            // From the paused playing screen to the verse and back: each
            // fades as an image, never as a live full-screen layer.
            child: AnimatedSwitcher(
              duration: const Duration(milliseconds: 1200),
              transitionBuilder: (child, animation) => SnapshotFadeTransition(
                opacity: animation,
                allowSnapshotting: true,
                child: child,
              ),
              child: _shown == TvRest.verse
                  ? TvVerseScreen(
                      key: const ValueKey(TvRest.verse),
                      appear: _appear,
                      lastStation: inputs.nowPlaying?.station,
                      onPlayLast: widget.onPlayLast)
                  : TvRestingScreen(
                      key: const ValueKey(TvRest.picture),
                      appear: _appear,
                      nowPlaying: inputs.nowPlaying),
            ),
          ),
        if (!showsOverlay && (_night.isAsleep || _rest == TvRest.chromeHidden))
          Focus(
            focusNode: _catcher,
            onKeyEvent: _swallow,
            child: const SizedBox.expand(),
          ),
        TvNowPlayingFlash(
          nowPlaying: inputs.nowPlaying,
          isResting: _rest != TvRest.none,
          overVideo: _rest == TvRest.chromeHidden,
        ),
        IgnorePointer(
          child: _Curtain(night: _night),
        ),
      ],
    );
  }
}

/// Black over everything once the sleep timer ran out, until a press. A
/// plain colour, painted, never a layer. It darkens slowly and brightens
/// at once. The night hours dim only the resting screens ([TvNightDim]).
class _Curtain extends StatelessWidget {
  const _Curtain({required this.night});

  final TvNightModes night;

  @override
  Widget build(BuildContext context) {
    final alpha = night.isAsleep ? 1.0 : 0.0;
    return TweenAnimationBuilder<double>(
      tween: Tween(end: alpha),
      duration: Duration(milliseconds: night.isAsleep ? 1200 : 300),
      curve: Curves.easeInOut,
      builder: (context, a, _) => a <= 0
          ? const SizedBox.shrink()
          : ColoredBox(color: Colors.black.withValues(alpha: a)),
    );
  }
}
