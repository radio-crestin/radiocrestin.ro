import 'dart:async';
import 'dart:developer' as developer;
import 'dart:ui' show AppExitResponse;

import 'package:app_links/app_links.dart';
import 'package:dpad/dpad.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:get_it/get_it.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../appAudioHandler.dart';
import '../services/analytics_service.dart';
import '../services/background_polling_policy.dart';
import '../services/desktop_menu_service.dart';
import '../services/network_service.dart';
import '../services/playlist_controller.dart';
import '../services/station_data_service.dart';
import '../services/station_deep_link.dart';
import '../types/Station.dart';
import '../utils.dart';
import 'ambient/tv_activity.dart';
import 'ambient/tv_ambient_settings.dart';
import 'ambient/tv_background_gallery.dart';
import 'ambient/tv_daily_verse.dart';
import 'ambient/tv_fireplace.dart';
import 'desktop_shell.dart';
import 'tv_lifecycle.dart';
import 'tv_logos.dart';
import 'tv_media_keys.dart';
import 'tv_platform.dart';
import 'tv_theme.dart';
import 'tv_youtube_auto_advance.dart';
import 'pages/tv_home.dart';
import 'pages/tv_settings.dart';

/// The TV and desktop app's root.
///
/// Android TV shows one screen ([TvHome]: the player over the station
/// rows, as Apple TV) and Settings over it; desktop has its own shell.
class TvShell extends StatefulWidget {
  const TvShell({super.key});

  @override
  State<TvShell> createState() => _TvShellState();
}

class _TvShellState extends State<TvShell> with WidgetsBindingObserver {
  bool _autoPlayDone = false;

  late final AppAudioHandler _audioHandler;
  late final StationDataService _stationDataService;
  final List<StreamSubscription> _subscriptions = [];
  final TvLifecycleTracker _lifecycle =
      TvLifecycleTracker(hiddenIsBackground: TvPlatform.isDesktop);
  late final TvYoutubeAutoAdvance _youtubeAutoAdvance;
  Station? _currentStation;

  /// Opens the station links on desktop (see [_initDesktopLinks]).
  late final StationDeepLinks _desktopLinks =
      StationDeepLinks(stations: _stationDataService.stations);

  /// Taken by every launch autoplay as it starts and by every new link as
  /// it arrives, before either awaits anything.
  ///
  /// An autoplay that finds it taken by someone else once its waits are
  /// over leaves the station alone: the link plays its own (or, naming
  /// none, starts the autoplay again), and a later autoplay is the one
  /// that plays.
  int _launchTurn = 0;

  /// How long quitting the desktop app may wait for its cleanup: the system
  /// holds the quit until [didRequestAppExit] answers.
  static const _exitCleanupBudget = Duration(seconds: 2);

  @override
  void initState() {
    super.initState();
    // Lock to landscape only on actual Android TV — desktop handles its own window
    if (TvPlatform.isAndroidTV) {
      SystemChrome.setPreferredOrientations([
        DeviceOrientation.landscapeLeft,
        DeviceOrientation.landscapeRight,
      ]);
    }

    _audioHandler = GetIt.instance<AppAudioHandler>();
    _stationDataService = GetIt.instance<StationDataService>();
    _currentStation = _audioHandler.currentStation.value;
    WidgetsBinding.instance.addObserver(this);

    // TV and desktop cannot embed YouTube. This shell is always mounted
    // (unlike Now Playing and its "up next" card), so it owns moving the
    // playlist past those items.
    final playlist = GetIt.instance<PlaylistController>();
    _youtubeAutoAdvance = TvYoutubeAutoAdvance(
      requests: playlist.youtubeRequest.stream,
      // Paused by the user (remote, media keys, mini player): wait.
      shouldPlay: playlist.youtubeShouldPlay.stream,
      onAdvance: (itemId) => playlist.notifyYoutubeItemEnded(itemId: itemId),
    );

    if (TvPlatform.isDesktop) {
      // As on the phone: the station of the link that opened the app, or
      // else the last station played, if the user wants it started.
      _initDesktopLinks();
    } else {
      _startAmbient();
      // Handle deep links (e.g. from TV home screen channel programs)
      _initDeepLinks();
      // Every logo decoded ahead: any station shows its own at once.
      _subscriptions
          .add(TvLogos.instance.follow(_stationDataService.stations.stream));
    }

    _subscriptions.add(
      _audioHandler.currentStation.stream.listen((station) {
        _currentStation = station;
      }),
    );

    // As on Apple TV, opening the app shows the station played last (or
    // the first one) without starting it; a link from the TV's home screen
    // plays its own.
    if (!TvPlatform.isDesktop && _currentStation == null) {
      _showLastStation();
    }
  }

  Future<void> _showLastStation() async {
    final stations = _stationDataService.stations;
    if (stations.value.isEmpty) {
      await stations.stream.firstWhere((list) => list.isNotEmpty);
    }
    if (!mounted || _autoPlayDone) return;
    _autoPlayDone = true;
    if (_audioHandler.currentStation.valueOrNull != null) return;
    final station = await _audioHandler.getLastPlayedStation() ??
        _stationDataService.visibleStations.firstOrNull;
    if (station == null || !mounted) return;
    if (_audioHandler.currentStation.valueOrNull != null) return;
    await _audioHandler.selectStation(station);
  }

  /// Android TV's resting screens: the pictures, the verse of the day,
  /// the night modes, and the remote's presses that wake them.
  void _startAmbient() {
    unawaited(TvSettingsDefaults.resetIfOutdated().then((_) {
      TvAmbientSettings.instance.reload();
      TvNightModes.instance.reload();
    }));
    TvActivity.instance.start();
    final gallery = TvBackgroundGallery.instance;
    unawaited(gallery.refresh());
    gallery.rotate(TvAmbientSettings.instance.pictureInterval);
    TvAmbientSettings.instance.addListener(() =>
        gallery.rotate(TvAmbientSettings.instance.pictureInterval));
    TvDailyVerse.instance.keepCurrent();
    TvNightModes.instance.onFallAsleep = _audioHandler.pause;
    TvFireplace.instance.start();
  }

  /// A station opened from the TV's home screen: the main screen goes to
  /// its playing screen once it plays.
  final _linkPlayed = ValueNotifier<int>(0);

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _youtubeAutoAdvance.dispose();
    _linkPlayed.dispose();
    for (final sub in _subscriptions) {
      sub.cancel();
    }
    super.dispose();
  }

  /// The lifecycle duties `HomePage` performs on mobile, minus the
  /// video/audio handoff and the stop on detach, which stay product
  /// decisions on TV and desktop.
  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    _audioHandler.recordLifecycleTransition(state.name);
    switch (_lifecycle.onTransition(state)) {
      case TvLifecycleAction.returnedToForeground:
        _onReturnedToForeground();
      case TvLifecycleAction.enteredBackground:
        _pausePollingIfUnwatched();
      case TvLifecycleAction.detached:
        _onDetached();
      case TvLifecycleAction.none:
        break;
    }
  }

  void _onReturnedToForeground() {
    // Opening the app starts the idle times again (Apple TV does too).
    if (TvPlatform.isAndroidTV) TvActivity.instance.touch();
    // Only while the handler reports playing: a reconnect calls play(), and
    // a video or playlist item the user paused must stay paused.
    if (_audioHandler.playbackState.value.playing) {
      _audioHandler.reconnectIfNeeded(
          trigger: ReconnectTrigger.lifecycleResumed);
    }
    // Full refresh + resume polling (picks up changes made while away).
    _stationDataService.onAppResumed();
  }

  void _pausePollingIfUnwatched() {
    final pause = BackgroundPollingPolicy.shouldPause(
      carConnected: _audioHandler.isCarConnected,
      casting: _audioHandler.isCasting,
      onMobileData: GetIt.instance<NetworkService>().isOnMobileData.value,
      // The broadcast state, so media_kit video mode counts as playing.
      playing: _audioHandler.playbackState.value.playing,
    );
    if (pause) _stationDataService.pausePolling();
  }

  void _onDetached() {
    // On Android TV the audio service can outlive the activity and keep
    // playing, and onTaskRemoved already ends the session when the task is
    // swiped away. On desktop, detaching means the app is exiting (macOS
    // never reports it: see didRequestAppExit).
    if (TvPlatform.isDesktop) {
      AnalyticsService.instance.endListening(reason: 'app_killed');
    }
    AnalyticsService.instance.flush();
  }

  /// Quitting the desktop app (⌘Q, Quit from the Dock, logging out) asks
  /// here first.
  ///
  /// The macOS engine never reports `detached`, and hiding, minimizing or
  /// closing the window only reports `hidden`, which leaves the radio
  /// playing. So this is where the listening session ends and playback
  /// stops before the app quits. Android TV is never asked.
  @override
  Future<AppExitResponse> didRequestAppExit() async {
    if (TvPlatform.isDesktop) await _cleanUpBeforeExit();
    return AppExitResponse.exit;
  }

  Future<void> _cleanUpBeforeExit() async {
    AnalyticsService.instance.endListening(reason: 'app_killed');
    try {
      await Future.wait([
        AnalyticsService.instance.flush(),
        _audioHandler.stop(),
      ]).timeout(_exitCleanupBudget);
    } catch (e) {
      // Quit anyway: the process ends the playback with it.
      developer.log('Cleanup before exit failed: $e', name: 'TvShell');
    }
  }

  /// Listens for station links on desktop: `radiocrestin://<slug>` and the
  /// share, NFC and radiocrestin.ro links, parsed as on the phone.
  ///
  /// The link that opened the app decides what plays; without one, the
  /// launch starts the last station played ([_autoPlayOnDesktop]).
  void _initDesktopLinks() {
    final appLinks = AppLinks();
    appLinks.getInitialLink().then(
      (uri) => uri == null ? _autoPlayOnDesktop() : _openDesktopLink(uri),
      onError: (Object e) {
        developer.log('Initial link error: $e', name: 'TvShell');
        _autoPlayOnDesktop();
      },
    );
    _subscriptions.add(
      appLinks.uriLinkStream.listen(
        _openDesktopLink,
        onError: (Object e) {
          developer.log('Deep link error: $e', name: 'TvShell');
        },
      ),
    );
  }

  /// Shows the window and plays the station [uri] names. A link that names
  /// none, or a station that is gone, opens the app the way a plain launch
  /// does.
  Future<void> _openDesktopLink(Uri uri) async {
    developer.log('Desktop deep link: $uri', name: 'TvShell');
    // The launch link also comes through the stream: open it once.
    if (_desktopLinks.isDuplicate(uri)) return;
    // Now, not once the station is found: a launch autoplay waiting for the
    // same station list would otherwise start the last station first.
    _launchTurn++;
    // The window may have been closed, with the radio left playing.
    unawaited(DesktopMenuService.showWindow());
    try {
      final slug = StationDeepLinks.slugOf(uri);
      final station = await _desktopLinks.stationFor(slug);
      if (!mounted) return;
      if (station == null) {
        if (slug.isNotEmpty) {
          developer.log('Station not found for slug: $slug', name: 'TvShell');
        }
        await _autoPlayOnDesktop();
        return;
      }
      _autoPlayDone = true;
      await _audioHandler.playStation(station, fromFavorites: false);
    } catch (e) {
      developer.log('Deep link failed: $e', name: 'TvShell');
    }
  }

  /// Starts the last station played once the list has loaded, or only
  /// shows it in the player when "Pornește automat ultima stație" is off,
  /// as `HomePage.playerAutoplay` does on the phone. Runs once per launch,
  /// and gives way to a link that arrives while it waits ([_launchTurn]).
  Future<void> _autoPlayOnDesktop() async {
    if (_autoPlayDone) return;
    final turn = ++_launchTurn;
    try {
      await _desktopLinks.loadedStations();
      if (_autoPlayOvertaken(turn)) return;
      // A click or a media key picked a station meanwhile.
      if (_audioHandler.currentStation.valueOrNull != null) {
        _autoPlayDone = true;
        return;
      }
      final station = await _audioHandler.getLastPlayedStation();
      if (_autoPlayOvertaken(turn)) return;
      _autoPlayDone = true;
      if (station == null) return;
      final prefs = GetIt.instance<SharedPreferences>();
      if (prefs.getBool('_autoStartStation') ?? false) {
        await _audioHandler.playStation(station);
      } else {
        await _audioHandler.selectStation(station);
      }
    } catch (e) {
      developer.log('Launch autoplay failed: $e', name: 'TvShell');
    }
  }

  /// Whether the autoplay that took [turn] must leave the station alone:
  /// the shell is gone, a link chose a station, or a link or a later
  /// autoplay has come since it started.
  bool _autoPlayOvertaken(int turn) =>
      !mounted || _autoPlayDone || turn != _launchTurn;

  void _initDeepLinks() {
    final appLinks = AppLinks();

    // Handle initial link (cold start from TV channel program)
    appLinks.getInitialLink().then((uri) {
      if (uri != null) _handleDeepLink(uri);
    });

    // Handle links while running
    _subscriptions.add(
      appLinks.uriLinkStream.listen(
        (uri) => _handleDeepLink(uri),
        onError: (err) {
          developer.log('Deep link error: $err', name: 'TvShell');
        },
      ),
    );
  }

  void _handleDeepLink(Uri uri) {
    developer.log('TV deep link: $uri', name: 'TvShell');

    // Extract station slug from URI
    String slug;
    if (uri.scheme == 'radiocrestin') {
      // radiocrestin://{slug}
      slug = uri.host;
    } else {
      // https://www.radiocrestin.ro/radio/{slug}
      final segments = uri.pathSegments;
      slug = segments.isNotEmpty ? segments.last : '';
    }

    if (slug.isEmpty || _desktopLinks.isDuplicate(uri)) return;
    unawaited(_playLinked(slug, uri));
  }

  /// Plays the station a link names once the list has loaded (a launch
  /// from the TV's home screen comes before it); a playlist at the item
  /// and the moment the link names ("Continue watching").
  Future<void> _playLinked(String slug, Uri uri) async {
    final station = await _desktopLinks.stationFor(slug);
    if (!mounted) return;
    if (station == null) {
      developer.log('Station not found for slug: $slug', name: 'TvShell');
      return;
    }
    _autoPlayDone = true;
    // Before the tune-in, whose future may last as long as the item plays:
    // the main screen waits for it to play.
    _linkPlayed.value++;
    await _audioHandler.playStation(
      station,
      fromFavorites: false,
      startPlaylistItemId: Utils.playlistItemIdFromUri(uri),
      startPlaylistPosition: Utils.playlistPositionFromUri(uri),
    );
  }

  void _openSettings() {
    Navigator.of(context).push(PageRouteBuilder<void>(
      settings: const RouteSettings(name: '/tv-settings'),
      transitionDuration: const Duration(milliseconds: 250),
      reverseTransitionDuration: const Duration(milliseconds: 200),
      pageBuilder: (context, _, __) =>
          TvSettings(onClose: () => Navigator.of(context).pop()),
      // Slides in: a move, never a fade of the whole page.
      transitionsBuilder: (context, animation, _, child) => SlideTransition(
        position: Tween(begin: const Offset(1, 0), end: Offset.zero).animate(
            CurvedAnimation(parent: animation, curve: Curves.easeOutCubic)),
        child: child,
      ),
    ));
  }

  @override
  Widget build(BuildContext context) {
    // Desktop gets its own shell (browse + bottom mini player + drawer)
    if (TvPlatform.isDesktop) {
      return DesktopShell(youtubeCountdown: _youtubeAutoAdvance.countdown);
    }

    // Android TV: one screen. The D-pad navigator moves the focus where
    // the screen doesn't steer it itself; the media keys act everywhere.
    return DpadNavigator(
      enabled: true,
      child: TvMediaKeys(
        child: Scaffold(
          backgroundColor: TvColors.background,
          body: TvHome(
            onOpenSettings: _openSettings,
            youtubeCountdown: _youtubeAutoAdvance.countdown,
            linkPlayed: _linkPlayed,
          ),
        ),
      ),
    );
  }
}
