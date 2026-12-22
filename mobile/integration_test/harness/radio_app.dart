import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:audio_session/audio_session.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/scheduler.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:path_provider/path_provider.dart';
import 'package:radio_crestin/appAudioHandler.dart';
import 'package:radio_crestin/app_launch_options.dart';
import 'package:radio_crestin/components/FullAudioPlayer.dart';
import 'package:radio_crestin/components/MiniAudioPlayer.dart';
import 'package:radio_crestin/globals.dart' as globals;
import 'package:radio_crestin/main.dart';
import 'package:radio_crestin/pages/HomePage.dart';
import 'package:radio_crestin/pages/SettingsPage.dart';
import 'package:radio_crestin/pages/StoryViewerPage.dart';
import 'package:radio_crestin/services/announcements_service.dart';
import 'package:radio_crestin/services/stories_service.dart';
import 'package:radio_crestin/services/story_viewer_controller.dart';
import 'package:radio_crestin/services/api_maintenance.dart';
import 'package:radio_crestin/services/cast_service.dart';
import 'package:radio_crestin/services/network_service.dart';
import 'package:radio_crestin/services/home_display.dart';
import 'package:radio_crestin/services/playback_preferences.dart';
import 'package:radio_crestin/services/station_filter.dart';
import 'package:radio_crestin/services/video_playback_service.dart';
import 'package:radio_crestin/services/video_subtitles.dart';
import 'package:radio_crestin/tv/ambient/tv_idle_layer.dart';
import 'package:radio_crestin/tv/home/tv_main_screen.dart';
import 'package:radio_crestin/tv/home/tv_station_tile.dart';
import 'package:radio_crestin/tv/player/tv_player_pane.dart';
import 'package:radio_crestin/tv/tv_platform.dart';
import 'package:radio_crestin/tv/widgets/tv_focusable.dart';
import 'package:radio_crestin/widgets/playlist_player_section.dart';
import 'package:radio_crestin/widgets/video_overlay_controls.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:sliding_up_panel2/sliding_up_panel2.dart';

import 'fake_cast_service.dart';
import 'fake_radio_server.dart';
import 'network_conditions.dart';
import 'start_timing.dart';
import 'station_catalog.dart';
import 'ui_stalls.dart';

/// The app under test, launched once per run against [server] and driven
/// like a listener would, through its screens.
///
/// Every test of a run shares the one app process, as its services are
/// app-wide singletons; [e2eTest] gives each test the app back on its home
/// screen, silent, on a healthy network.
class RadioApp {
  RadioApp._(this.server);

  static RadioApp? _current;
  static FlutterExceptionHandler? _appErrorHandler;

  /// Where Settings keeps "start the last station on launch".
  static const _autoStartPrefsKey = '_autoStartStation';

  /// Where the app counts actions toward its review dialog.
  static const _reviewStatusPrefsKey = '_reviewStatus';

  /// Where Settings keeps "Mod dezvoltator".
  static const _developerModePrefsKey = 'developer_mode_enabled';

  final FakeRadioServer server;
  late WidgetTester tester;

  AppAudioHandler get audio => GetIt.instance<AppAudioHandler>();
  NetworkService get network => GetIt.instance<NetworkService>();

  /// The Chromecast and its receiver (phones only; registered after the
  /// first frame).
  FakeCastService get cast => GetIt.instance<CastService>() as FakeCastService;

  /// Launches the app on a fresh install, or puts the running one back on
  /// its home screen.
  ///
  /// [beforeLaunch] runs on the fresh install, before the app starts: to
  /// leave on the device what an older version would have.
  ///
  /// [withoutScreen] launches it as Android does for its player alone, when
  /// Bluetooth, Android Auto or the system's media controls bind the
  /// player's service: no activity has reported a lifecycle state yet, and
  /// the frames it builds show nowhere, until [showApp]. Android only, and
  /// only for a fresh install.
  static Future<RadioApp> open(
    WidgetTester tester,
    FakeRadioServer server, {
    Future<void> Function()? beforeLaunch,
    bool withoutScreen = false,
  }) async {
    var app = _current;
    if (app == null) {
      app = _current = RadioApp._(server)..tester = tester;
      if (withoutScreen) {
        // The activity that runs the tests reported itself resumed.
        tester.binding.resetInternalState();
        app._shown = false;
      }
      await app._launch(beforeLaunch);
    } else {
      assert(!withoutScreen, 'only a fresh install launches without a screen');
      app.tester = tester;
      FlutterError.onError = _appErrorHandler;
      // The test framework emptied the screen after the last test.
      runApp(const RadioCrestinApp(promptsForUpdates: false));
    }
    if (!withoutScreen) await app._waitForStationList();
    return app;
  }

  /// Opens the app launched [withoutScreen], as the listener does from the
  /// launcher: an activity shows it, and it reaches the station list.
  Future<void> showApp() async {
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    _shown = true;
    await _waitForStationList();
  }

  /// False from a launch [withoutScreen] until [showApp].
  bool _shown = true;

  /// Waits for what a launch [withoutScreen] gets to: its home page, built
  /// in the first frame though nothing shows it, and the server's stations
  /// in place of the app's bundled list (whose streams are on the internet).
  Future<void> waitForLaunchWithoutScreen() => waitFor(
        () =>
            find.byType(HomePage).evaluate().isNotEmpty &&
            audio.stationDataService.stations.value
                .any((station) => station.slug == Stations.alpha.slug),
        reason: 'the home page and the station list, without a screen',
        timeout: const Duration(seconds: 30),
      );

  /// Builds the app's screens anew, as a launch does: Home loads what the
  /// API serves now. The process, and so its services, stay.
  Future<void> relaunch() async {
    runApp(const SizedBox.shrink());
    await tester.pump();
    _watchFirstHomeFrame();
    runApp(const RadioCrestinApp(promptsForUpdates: false));
    await _waitForStationList();
  }

  /// Whether the first frame with the station list, at the last relaunch,
  /// already had the announcement card, settled: not growing or fading in.
  bool? cardInFirstHomeFrame;

  void _watchFirstHomeFrame() {
    cardInFirstHomeFrame = null;
    void check(Duration _) {
      if (find.byKey(_rowKey(Stations.alpha)).evaluate().isEmpty) {
        SchedulerBinding.instance.addPostFrameCallback(check);
        return;
      }
      cardInFirstHomeFrame = announcementCard.evaluate().isNotEmpty &&
          // The empty slot is still there while the card switches in.
          find.byKey(const ValueKey('no-announcements')).evaluate().isEmpty;
    }

    SchedulerBinding.instance.addPostFrameCallback(check);
  }

  Future<void> _waitForStationList() => waitFor(
        () => TvPlatform.isAndroidTV
            ? _tvShowsStations
            : find.byKey(_rowKey(Stations.alpha)).evaluate().isNotEmpty,
        reason: 'the station list to show',
        timeout: const Duration(seconds: 30),
      );

  /// Android TV: its one screen, with the server's stations in its rows.
  bool get _tvShowsStations =>
      find.byType(TvMainScreen).evaluate().isNotEmpty &&
      find
          .byWidgetPredicate((widget) =>
              widget is TvStationTile &&
              widget.station.slug == Stations.alpha.slug)
          .evaluate()
          .isNotEmpty;

  // ── Android TV: the remote ────────────────────────────────────────────

  /// Presses [key] on the remote, as a short press: down, then up.
  Future<void> pressRemote(LogicalKeyboardKey key) async {
    await tester.sendKeyEvent(key, platform: 'android');
    await tester.pump(const Duration(milliseconds: 100));
  }

  /// Holds [key] for [duration], with Android's key repeats while it is
  /// down, then lets it go.
  Future<void> holdRemote(LogicalKeyboardKey key, Duration duration) async {
    await tester.sendKeyDownEvent(key, platform: 'android');
    final end = DateTime.now().add(duration);
    while (DateTime.now().isBefore(end)) {
      await tester.pump(const Duration(milliseconds: 50));
      await tester.sendKeyRepeatEvent(key, platform: 'android');
    }
    await tester.sendKeyUpEvent(key, platform: 'android');
    await tester.pump(const Duration(milliseconds: 100));
  }

  /// The widget of type [T] around the control in focus, if any.
  T? focusedIn<T extends Widget>() =>
      FocusManager.instance.primaryFocus?.context
          ?.findAncestorWidgetOfExactType<T>();

  /// Presses [key] until [condition] holds, as a listener moves the focus
  /// until it reaches what they look for.
  Future<void> pressRemoteUntil(
    LogicalKeyboardKey key,
    bool Function() condition, {
    required String reason,
    int presses = 20,
  }) async {
    for (var n = 0; n < presses && !condition(); n++) {
      await pressRemote(key);
    }
    if (!condition()) fail('$reason after $presses presses; ${describe()}');
  }

  /// What TalkBack reads for the Android TV control in focus: a menu's
  /// row, a sheet's song, "Gata".
  String? get focusedLabel => focusedIn<TvFocusable>()?.semanticLabel;

  /// The station card in focus on Android TV, if any.
  String? get focusedCardSlug => focusedIn<TvStationTile>()?.station.slug;

  /// Moves along a row with [arrow] until its end, or [station]'s card.
  Future<void> _moveToRowEnd(
      LogicalKeyboardKey arrow, FakeStation station) async {
    String? before;
    while (focusedCardSlug != station.slug && focusedCardSlug != before) {
      before = focusedCardSlug;
      await pressRemote(arrow);
    }
  }

  /// Android TV: brings the focus down to the rows, onto [station]'s card,
  /// and presses it, as the listener does with the remote.
  Future<DateTime> pressCard(FakeStation station) async {
    // A station's page over the list: Back goes to the list.
    for (var n = 0; n < 2 && focusedIn<TvPlayerPane>() != null; n++) {
      await tester.binding.handlePopRoute();
      await pumpFor(const Duration(milliseconds: 500));
    }
    await pressRemoteUntil(
        LogicalKeyboardKey.arrowDown, () => focusedCardSlug != null,
        reason: 'the focus to reach the rows, from '
            '${FocusManager.instance.primaryFocus}',
        presses: 3);
    // Each row from its start to its end, then down to the next one.
    for (var row = 0; row < 12 && focusedCardSlug != station.slug; row++) {
      await _moveToRowEnd(LogicalKeyboardKey.arrowLeft, station);
      await _moveToRowEnd(LogicalKeyboardKey.arrowRight, station);
      if (focusedCardSlug != station.slug) {
        await pressRemote(LogicalKeyboardKey.arrowDown);
      }
    }
    if (focusedCardSlug != station.slug) {
      fail("the focus didn't reach ${station.title}'s card; ${describe()}");
    }
    final pressedAt = DateTime.now();
    await pressRemote(LogicalKeyboardKey.select);
    return pressedAt;
  }

  Future<void> _launch(Future<void> Function()? beforeLaunch) async {
    await _wipeAppData();
    await beforeLaunch?.call();
    await runRadioCrestin(AppLaunchOptions(
      apiBaseUrl: server.apiBaseUrl,
      internetProbes: [
        InternetProbe(server.internetProbeUrl, (r) => r.statusCode == 204),
      ],
      // Its HLS takes the production path: start variants, and on iOS the
      // hold proxy.
      liveOriginHosts: {server.host},
      reportsAnalytics: false,
      registersForPush: false,
      promptsForUpdates: false,
      castService: FakeCastService.new,
    ));
    // The app chains its error handlers onto the test's: an error it
    // filters as benign passes, any other still fails the test.
    _appErrorHandler = FlutterError.onError;
  }

  /// What a fresh install has: no settings, cache, favorites or history.
  ///
  /// Auto-start is off, so every test starts silent. With it on, a fresh
  /// install would start a station from the app's bundled list, a real one
  /// streamed over the internet, before the fake catalog arrives.
  static Future<void> _wipeAppData() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.clear();
    await prefs.setBool(_autoStartPrefsKey, false);
    final directories = [
      await getApplicationDocumentsDirectory(),
      await getApplicationSupportDirectory(),
      await getTemporaryDirectory(),
    ];
    for (final directory in directories) {
      if (!directory.existsSync()) continue;
      for (final entry in directory.listSync()) {
        try {
          entry.deleteSync(recursive: true);
        } on FileSystemException {
          // The OS holds a few of its own files; they carry no app state.
        }
      }
    }
  }

  /// Back to silence, a healthy network and default settings, after a test.
  Future<void> reset() async {
    // A story viewer a failed test left open would cover Home.
    await closeStoryViewer();
    server.reset();
    // Out of the API's maintenance, as at its first normal answer.
    if (ApiMaintenance.instance.isActive) {
      await audio.stationDataService.refreshStations();
      ApiMaintenance.instance.reset();
    }
    if (GetIt.instance.isRegistered<CastService>() && cast.isCasting.value) {
      await cast.disconnect();
    }
    await audio.stop();
    // Every station listed again ("Posturi afișate": "Toate", nothing picked).
    await audio.stationDataService.setStationFilter(const StationFilter());
    // Rows and every category ("Aranjare", "Categorii").
    await audio.stationDataService.setHomeDisplay(const HomeDisplay());
    PlaybackPreferences.changePreferDirectStreams(false);
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove(PlaybackPreferences.preferDirectStreamsKey);
    await prefs.remove(_developerModePrefsKey);
    // No subtitles chosen: the next video shows libmpv's pick.
    await prefs.remove(VideoSubtitles.savedKey);
    // Off, as a fresh install has it here: on, every relaunch would start
    // a station.
    await prefs.setBool(_autoStartPrefsKey, false);
    // No "5 stars" review dialog: the actions it counts add up over a run,
    // and its barrier would cover Home in the tests after it.
    await prefs.setString(_reviewStatusPrefsKey,
        jsonEncode({'actions_made': 0, 'review_completed': true}));
    // The test framework checks its handler is back when a test ends.
    FlutterError.onError = _bindingErrorHandler;
  }

  static FlutterExceptionHandler? _bindingErrorHandler;

  /// Remembers the test's own error handler, before the app's takes over.
  static void captureBindingErrorHandler() =>
      _bindingErrorHandler = FlutterError.onError;

  // ── Actions, as the listener does them ─────────────────────────────────

  static Key _rowKey(FakeStation station) =>
      ValueKey('station-${station.slug}');

  static final _anyRow = find.byWidgetPredicate((widget) =>
      widget.key is ValueKey<String> &&
      (widget.key! as ValueKey<String>).value.startsWith('station-'));

  /// Drags the station list, as a listener does, until [station]'s row can
  /// be tapped: from the top down, as the list sorts by recommendation, so
  /// a row can be anywhere in it.
  ///
  /// Not `ensureVisible`/`scrollUntilVisible`: the home list's viewport
  /// reports an infinite offset to reveal a row (inside its sticky
  /// header's group), so those jump to the end of the list.
  Future<Finder> showStation(FakeStation station) async {
    if (!await listsStation(station)) {
      fail('${station.title} is not in the station list; ${describe()}');
    }
    return find.byKey(_rowKey(station)).hitTestable();
  }

  /// Whether the station list has [station]: drags it from the top down
  /// until its row can be tapped or the list ends (see [showStation]).
  Future<bool> listsStation(FakeStation station) async {
    final row = find.byKey(_rowKey(station)).hitTestable();
    final position = await scrollToTop();
    for (var step = 0; step < 40 && row.evaluate().isEmpty; step++) {
      if (position.pixels >= position.maxScrollExtent) break;
      await _dragList(up: false);
    }
    return row.evaluate().isNotEmpty;
  }

  /// Opens [link] in the app, as the system hands it a tapped link or an
  /// NFC tag (app_links' event channel).
  Future<void> openLink(String link) async {
    await tester.binding.defaultBinaryMessenger.handlePlatformMessage(
      'com.llfbandit.app_links/events',
      const StandardMethodCodec().encodeSuccessEnvelope(link),
      null,
    );
    await tester.pump();
  }

  /// Drags the station list back to its top, where the announcement card
  /// is.
  Future<ScrollPosition> scrollToTop() async {
    final position = Scrollable.of(_anyRow.evaluate().first).position;
    for (var step = 0; step < 40; step++) {
      if (position.pixels <= position.minScrollExtent) break;
      await _dragList(up: true);
    }
    return position;
  }

  /// Drags the station list by a third of a screen, then lets it settle.
  Future<void> _dragList({required bool up}) async {
    final distance = tester.view.physicalSize.height /
        tester.view.devicePixelRatio /
        3;
    await tester.drag(_anyRow.hitTestable().first,
        Offset(0, up ? distance : -distance));
    await pumpFor(const Duration(milliseconds: 600));
  }

  /// The slugs of every row of the station list, Favorite's included, from
  /// its top to its end.
  Future<Set<String>> listedStationSlugs() async {
    final slugs = <String>{};
    void collect() {
      for (final row in _anyRow.evaluate()) {
        final key = (row.widget.key! as ValueKey<String>).value;
        slugs.add(key.substring('station-'.length));
      }
    }

    final position = await scrollToTop();
    collect();
    for (var step = 0; step < 40; step++) {
      if (position.pixels >= position.maxScrollExtent) break;
      await _dragList(up: false);
      collect();
    }
    await scrollToTop();
    return slugs;
  }

  /// Scrolls the station list a third of the screen further down, or with
  /// [up] back up.
  Future<void> scrollStations({bool up = false}) => _dragList(up: up);

  /// Taps [station] in the station list.
  Future<DateTime> tapStation(FakeStation station) async {
    final row = await showStation(station);
    final at = DateTime.now();
    await tester.tap(row);
    await tester.pump();
    return at;
  }

  Finder get _miniPlayer => find.byType(MiniAudioPlayer);

  /// Taps the mini player's play/pause button.
  Future<void> tapMiniPlayerButton() async {
    final button = find.descendant(
      of: _miniPlayer,
      matching: find.byWidgetPredicate((widget) =>
          widget is Icon &&
          (widget.icon == Icons.pause_rounded ||
              widget.icon == Icons.play_arrow_rounded)),
    );
    await tester.tap(button.first);
    await tester.pump();
  }

  /// Opens the full player from the mini player, with a tap on the
  /// station's name (shown twice without a song: its line names it too).
  Future<void> openFullPlayer() async {
    await tester.tap(find
        .descendant(
          of: _miniPlayer,
          matching: find.text(audio.currentStation.value!.title),
        )
        .first);
    await pumpFor(const Duration(seconds: 1));
  }

  PanelController get _fullPlayerPanel => tester
      .widget<FullAudioPlayer>(find.byType(FullAudioPlayer))
      .slidingUpPanelController;

  /// Waits for the full player to be open: a video opens it on its own,
  /// a radio from the mini player.
  Future<void> showFullPlayer() async {
    await pumpFor(const Duration(seconds: 1));
    if (!_fullPlayerPanel.isPanelOpen) await openFullPlayer();
    await waitFor(() => _fullPlayerPanel.isPanelOpen,
        reason: 'the full player to open');
  }

  /// Closes the full player, back to the station list, as a swipe down
  /// does.
  Future<void> closeFullPlayer() async {
    // Its future ends with the slide, which moves only as frames are
    // pumped: awaited alone, it never ends.
    unawaited(_fullPlayerPanel.close());
    await waitFor(() => _fullPlayerPanel.isPanelClosed,
        reason: 'the full player to close');
  }

  /// Opens a playlist's items from "Listă" in the full player, where a
  /// listener picks another one.
  Future<void> showPlaylistItems() async {
    await showFullPlayer();
    await tapText('Listă');
    await waitFor(() => find.byType(PlaylistItemsSheet).evaluate().isNotEmpty,
        reason: "the playlist's items to open");
  }

  /// Taps the button with [tooltip].
  Future<DateTime> tapTooltip(String tooltip) async {
    final at = DateTime.now();
    await tester.tap(find.byTooltip(tooltip).hitTestable());
    await tester.pump();
    return at;
  }

  /// Taps the control a screen reader reads as [label], such as the full
  /// player's like button, which has no tooltip.
  Future<void> tapSemanticsLabel(String label) async {
    final control = find.byWidgetPredicate(
        (widget) => widget is Semantics && widget.properties.label == label);
    await tester.tap(control.hitTestable().first);
    await pumpFor(const Duration(seconds: 1));
  }

  /// Opens Settings from the home screen's app bar.
  Future<void> openSettings() async {
    await tapTooltip('Setări');
    await pumpFor(const Duration(seconds: 1));
  }

  /// Scrolls Settings to the row titled [title] and taps it.
  Future<void> tapSetting(String title) async {
    final row = find.ancestor(
        of: find.text(title), matching: find.byType(ListTile));
    await tester.scrollUntilVisible(row, 200, scrollable: _settingsScrollable);
    // Whole, at the top: at the bottom edge it may sit under the player.
    await tester.ensureVisible(row);
    await pumpFor(const Duration(milliseconds: 500));
    await tester.tap(row.hitTestable());
    await pumpFor(const Duration(seconds: 1));
  }

  Finder get _settingsScrollable => find
      .descendant(of: find.byType(SettingsPage), matching: find.byType(Scrollable))
      .first;

  /// Scrolls Settings to the switch of the row titled [title] and flips it.
  Future<DateTime> toggleSetting(String title) async {
    final row = find.ancestor(
        of: find.text(title), matching: find.byType(ListTile));
    await tester.scrollUntilVisible(row, 200, scrollable: _settingsScrollable);
    final toggle = find
        .descendant(of: row, matching: find.byType(Switch))
        .hitTestable();
    if (toggle.evaluate().isEmpty) {
      fail('The "$title" switch cannot be tapped; ${describe()}');
    }
    final at = DateTime.now();
    await tester.tap(toggle);
    await pumpFor(const Duration(seconds: 1));
    return at;
  }

  /// Presses the system BACK button: the top route pops or, on the home
  /// screen, Android takes the app off the screen.
  Future<DateTime> pressBack() async {
    final at = DateTime.now();
    await tester.binding.handlePopRoute();
    await _waitInRealTime(() => !_onScreen,
        reason: 'the app to leave the screen');
    return at;
  }

  /// Turns on Settings' "start the last station", which on iOS also starts
  /// it on every return to the app.
  Future<void> turnOnAutoStart() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(_autoStartPrefsKey, true);
  }

  /// Leaves on the fresh install what listening to [station] left, with
  /// Settings' "start the last station" on: what a launch would start.
  /// For `beforeLaunch`.
  static Future<void> leaveLastStation(FakeStation station) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(_autoStartPrefsKey, true);
    await prefs.setString(AppAudioHandler.LAST_PLAYED_MEDIA_ITEM, station.slug);
  }

  /// Presses play in the car, on a headset or in Android's media controls:
  /// the player's media session hands the app a play, with or without a
  /// station chosen.
  DateTime pressPlayOutsideApp() {
    final at = DateTime.now();
    unawaited(audio.play());
    return at;
  }

  /// Presses pause in the car, on a headset or in Android's media controls.
  Future<void> pressPauseOutsideApp() => audio.pause();

  /// Swipes the player out of Android's notification bar. Android tells
  /// the app the same way when it removes the notification by itself, 30
  /// minutes after a pause.
  Future<void> swipeAwayNotification() => audio.onNotificationDeleted();

  /// A phone call comes in, as the audio session reports it: an
  /// interruption that gives the audio back when it ends.
  void startCall() => audio.debugOnAudioInterruption(
      AudioInterruptionEvent(true, AudioInterruptionType.pause));

  /// The call ends, and the system lets the app play again.
  void endCall() => audio.debugOnAudioInterruption(
      AudioInterruptionEvent(false, AudioInterruptionType.pause));

  /// Switches to another app and back, as the system reports it: through
  /// the background and on the screen again.
  Future<void> leaveAndReturn() async {
    goToBackground();
    await comeBack();
  }

  /// Switches to another app, as the system reports it: the app waits in
  /// the background (paused).
  void goToBackground() {
    for (final state in const [
      AppLifecycleState.inactive,
      AppLifecycleState.hidden,
      AppLifecycleState.paused,
    ]) {
      tester.binding.handleAppLifecycleStateChanged(state);
    }
  }

  /// Runs [body] with the app in the background and brings it back
  /// whatever happens there: the tests after a failed one need it on the
  /// screen.
  Future<void> inBackground(Future<void> Function() body) async {
    goToBackground();
    try {
      await body();
    } finally {
      await comeBack();
    }
  }

  /// Comes back from [goToBackground].
  Future<void> comeBack() async {
    for (final state in const [
      AppLifecycleState.hidden,
      AppLifecycleState.inactive,
      AppLifecycleState.resumed,
    ]) {
      tester.binding.handleAppLifecycleStateChanged(state);
    }
    await _waitInRealTime(() => _onScreen,
        reason: 'the app to be on the screen again');
  }

  /// Whether the app is on the screen, waiting in the background (paused)
  /// or closed (detached).
  AppLifecycleState? get lifecycle => WidgetsBinding.instance.lifecycleState;

  /// The app is on the screen and draws frames. Off the screen it draws
  /// none, so waiting must not pump. Not read from [lifecycle], which the
  /// test framework clears after each test.
  bool get _onScreen => SchedulerBinding.instance.framesEnabled;

  /// What the listener sees: a launch [withoutScreen] draws frames that
  /// nothing shows.
  bool get _seen => _shown && _onScreen;

  /// Waits for [condition] without drawing frames, as a pump would never
  /// return while the app changes between on and off the screen.
  Future<void> _waitInRealTime(
    bool Function() condition, {
    required String reason,
    Duration timeout = const Duration(seconds: 10),
  }) async {
    final end = DateTime.now().add(timeout);
    while (!condition()) {
      if (DateTime.now().isAfter(end)) {
        fail('Timed out after ${timeout.inSeconds}s waiting for $reason; '
            'lifecycle=${lifecycle?.name}');
      }
      await Future<void>.delayed(_tickInterval);
    }
  }

  /// A cold start as far as announcements go: the service starts again
  /// from what it kept on the device and loads as the app's startup does,
  /// and Home is built anew. The rest of the app (audio, stations) runs on.
  ///
  /// [alwaysShow]: as a build with `ANNOUNCEMENTS_ALWAYS_SHOW=true`.
  Future<void> coldStartAnnouncements({bool alwaysShow = false}) async {
    final getIt = GetIt.instance;
    getIt<AnnouncementsService>().dispose();
    await getIt.unregister<AnnouncementsService>();
    final service = AnnouncementsService(
      prefs: await SharedPreferences.getInstance(),
      pushEnabled: false,
      alwaysShow: alwaysShow,
    );
    getIt.registerSingleton<AnnouncementsService>(service);
    await service.loadAtStartup();
    await relaunch();
  }

  /// A cold start as far as stories go: the service starts again from
  /// what it kept on the device, counts the app open, fetches the list,
  /// and Home is built anew (where a due story may open by itself).
  Future<void> coldStartStories() async {
    final getIt = GetIt.instance;
    await closeStoryViewer();
    getIt<StoriesService>().dispose();
    await getIt.unregister<StoriesService>();
    final service =
        StoriesService(prefs: await SharedPreferences.getInstance());
    getIt.registerSingleton<StoriesService>(service);
    await service.loadAtStartup();
    await service.refresh();
    await relaunch();
  }

  StoriesService get stories => GetIt.instance<StoriesService>();

  /// The open story viewer's state, or null when it is closed.
  StoryViewerPageState? get storyViewer {
    final viewer = find.byType(StoryViewerPage).evaluate();
    if (viewer.isEmpty) return null;
    return (viewer.first as StatefulElement).state as StoryViewerPageState;
  }

  /// Waits for the viewer to show story [slug], its slide's media loaded.
  Future<StoryViewerPageState> waitForStory(String slug) async {
    await waitFor(
      () {
        final controller = storyViewer?.controller;
        return controller != null &&
            controller.story.slug == slug &&
            !controller.pauses.contains(StoryPause.loading);
      },
      reason: 'the viewer to show story $slug; ${describeStories()}',
    );
    return storyViewer!;
  }

  /// Taps the bar's bubble of story [slug].
  Future<void> tapStoryBubble(String slug) async {
    await scrollToTop();
    await tester.tap(find.byKey(ValueKey('story-bubble-$slug')).hitTestable());
    await pumpFor(const Duration(milliseconds: 600));
  }

  /// The stories' slugs in the bar, in its order, with `*` after those
  /// with a coloured ring.
  List<String> get storyBar => [
        for (final bubble in stories.bubbles.value)
          '${bubble.story.slug}${bubble.highlighted ? '*' : ''}',
      ];

  /// Closes the story viewer if it is open, as Back does, with whatever
  /// a test left over it (the comments sheet, a dialog).
  Future<void> closeStoryViewer() async {
    if (storyViewer == null) return;
    globals.navigatorKey.currentState?.popUntil((route) => route.isFirst);
    await waitFor(() => storyViewer == null, reason: 'the viewer to close');
  }

  /// Where the viewer is, for a failure's message.
  String describeStories() {
    final controller = storyViewer?.controller;
    final where = controller == null
        ? 'viewer closed'
        : 'viewer on ${controller.story.slug} slide ${controller.slideIndex} '
            'progress ${controller.progress.toStringAsFixed(2)} '
            'paused ${controller.pauses.map((p) => p.name)}';
    return '$where; bar $storyBar';
  }

  /// Pulls the station list down from its top, as a listener refreshes.
  Future<void> pullToRefresh() async {
    final position = Scrollable.of(_anyRow.evaluate().first).position;
    for (var step = 0; step < 40; step++) {
      if (position.pixels <= position.minScrollExtent) break;
      await _dragList(up: true);
    }
    // Far enough to arm the indicator through iOS's bounce friction.
    await tester.timedDrag(_anyRow.hitTestable().first, const Offset(0, 600),
        const Duration(milliseconds: 800));
    await pumpFor(const Duration(seconds: 3));
  }

  /// The announcement card on Home.
  static final announcementCard =
      find.byKey(const ValueKey('announcement-card'));

  /// The texts on the announcement card, for a failure's message: all of
  /// them, and those a tap would reach (what is not covered).
  String describeCard() {
    String texts(Finder finder) => finder
        .evaluate()
        .map((element) => (element.widget as Text).data)
        .whereType<String>()
        .join(' | ');
    final all = find.descendant(
        of: announcementCard, matching: find.byType(Text));
    var hit = '';
    if (all.evaluate().isNotEmpty) {
      // What a tap at the first text's center reaches first.
      final path = tester.hitTestOnBinding(tester.getCenter(all.first)).path;
      hit = path.take(4).map((entry) {
        final target = entry.target;
        final creator = target is RenderObject ? target.debugCreator : null;
        return creator is DebugCreator
            ? creator.element.widget.runtimeType.toString()
            : target.runtimeType.toString();
      }).join(' > ');
    }
    return 'on the card: ${texts(all)}; reachable: '
        '${texts(all.hitTestable())}; a tap there hits: $hit';
  }

  /// Swipes the announcement card to the next announcement.
  Future<void> swipeAnnouncement() async {
    await tester.drag(announcementCard.hitTestable(), const Offset(-300, 0));
    await pumpFor(const Duration(seconds: 1));
  }

  /// Taps the on-screen text [text], such as a button's label.
  Future<void> tapText(String text) async {
    await tester.tap(find.text(text).hitTestable());
    await pumpFor(const Duration(seconds: 1));
  }

  /// Taps "Ascunde" on the announcement on screen.
  Future<void> tapDismiss() => tapKey('announcement-dismiss');

  /// Whether a widget keyed [key] is on the screen where it can be tapped.
  bool findsKey(String key) =>
      find.byKey(ValueKey(key)).hitTestable().evaluate().isNotEmpty;

  /// Taps the widget keyed [key]; answers when.
  Future<DateTime> tapKey(String key) async {
    final at = DateTime.now();
    await tester.tap(find.byKey(ValueKey(key)).hitTestable().first);
    await pumpFor(const Duration(seconds: 1));
    return at;
  }

  /// Whether [text] is on the screen where a listener could tap it.
  bool showsText(String text) =>
      find.text(text, findRichText: true).hitTestable().evaluate().isNotEmpty;

  /// The home card's place in its list, "i din n", as a screen reader reads
  /// it: the card shows only the arrows. Null with one announcement or none.
  String? get announcementPosition {
    final found = find
        .byKey(const ValueKey('announcement-position'))
        .hitTestable()
        .evaluate();
    if (found.isEmpty) return null;
    return (found.first.widget as Semantics).properties.label;
  }

  bool showsPosition(String position) => announcementPosition == position;

  // ── Video ──────────────────────────────────────────────────────────────

  VideoPlaybackService get video => audio.videoService;

  /// Expects the video whose URL has [urlPart] to start within [within] of
  /// the tap [tap] makes (it answers when): its first frame, then its
  /// picture and sound moving, in the player on the screen. Answers how
  /// long each took.
  ///
  /// Timed from the player's own events, which it listens to from before
  /// the tap, not from the 200 ms ticks [waitFor] draws at.
  Future<VideoStart> expectVideoStarts(
    String urlPart, {
    required Future<DateTime> Function() tap,
    Duration within = const Duration(seconds: 20),
  }) async {
    DateTime? openedAt;
    DateTime? frameAt;
    DateTime? movingAt;
    Duration? movingFrom;
    void check() {
      if (!(video.url?.contains(urlPart) ?? false)) return;
      final now = DateTime.now();
      openedAt ??= now;
      if (frameAt == null && video.hasRenderedFrame) frameAt = now;
      // Before its first frame, the position can still be the media
      // before's, playing on until the new one loads.
      if (frameAt == null || movingAt != null) return;
      if (!video.isPlaying || video.isBuffering) return;
      final position = video.position;
      if (movingFrom == null || position < movingFrom!) {
        movingFrom = position;
      }
      if (position - movingFrom! >= const Duration(milliseconds: 300)) {
        movingAt = now;
      }
    }

    final subscriptions = [
      video.hasFrameStream.listen((_) => check()),
      video.positionStream.listen((_) => check()),
      video.playingStream.listen((_) => check()),
    ];
    final stalls = UiStallMeter.start();
    final since = await tap();
    try {
      await waitFor(() {
        check();
        return frameAt != null && movingAt != null;
      }, reason: 'the video $urlPart to show and move', timeout: within);
    } finally {
      stalls.stop();
      for (final subscription in subscriptions) {
        await subscription.cancel();
      }
    }
    expect(find.byType(VideoPlayerStage), findsWidgets,
        reason: 'the full player shows the picture');
    expect(audio.playbackState.value.playing, isTrue,
        reason: 'the lock screen and notification show it playing');
    final start = VideoStart(
        opened: openedAt!.difference(since),
        firstFrame: frameAt!.difference(since),
        moving: movingAt!.difference(since),
        longestUiStall: stalls.longest);
    // ignore: avoid_print
    print('VIDEO START $urlPart on ${Platform.operatingSystem}: $start');
    return start;
  }

  // ── What the listener hears and sees ───────────────────────────────────

  /// The station the player has, as the fake server knows it.
  FakeStation get currentStation =>
      Stations.bySlug(audio.currentStation.value!.slug);

  /// Expects [station] to play within [within]: the player renders its
  /// audio (its position moves for [listenFor]), its stream was fetched
  /// from the server, and, on the screen, the mini player shows it playing.
  Future<void> expectPlaying(
    FakeStation station, {
    required DateTime since,
    Duration within = const Duration(seconds: 20),
    Duration listenFor = const Duration(seconds: 5),
  }) async {
    // Its stream fetched since [since] too: the player can still be
    // playing what it buffered before (an outage drains it), and its
    // position starts over once the new load replaces it.
    await waitFor(
      () =>
          _isPlaying(station) &&
          server.mediaBytesSent(station, since: since) > 0,
      reason: '${station.title} to play from its stream',
      timeout: within,
    );
    await expectAudioAdvances(listenFor);
    // Off the screen nobody sees the mini player.
    if (!_seen) return;
    expect(
      find.descendant(of: _miniPlayer, matching: find.text(station.title)),
      findsWidgets,
      reason: 'the mini player shows ${station.title}',
    );
    expect(
      find.descendant(
          of: _miniPlayer, matching: find.byIcon(Icons.pause_rounded)),
      findsOneWidget,
      reason: 'the mini player offers to pause',
    );
  }

  /// Expects [station] to play from its [origin] stream (HLS or MP3) within
  /// [within] of [since], and its other stream to stop sending.
  ///
  /// The mini player is not checked: Settings may cover it.
  Future<void> expectPlayingFrom(
    FakeStation station,
    Origin origin, {
    required DateTime since,
    Duration within = const Duration(seconds: 20),
  }) async {
    final wantsHls = origin == Origin.hls;
    await waitFor(
      () =>
          _isPlaying(station) && (audio.loadedStreamType == 'HLS') == wantsHls,
      reason: '${station.title} to play its ${origin.name} stream',
      timeout: within,
    );
    await expectAudioAdvances(const Duration(seconds: 5));
    expect(server.mediaBytesSent(station, since: since, origin: origin),
        greaterThan(0),
        reason: 'the audio came from the ${origin.name} stream');

    final other = wantsHls ? Origin.mp3 : Origin.hls;
    int otherBytes() =>
        server.mediaBytesSent(station, since: since, origin: other);
    await pumpFor(const Duration(seconds: 2));
    final settledBytes = otherBytes();
    await pumpFor(const Duration(seconds: 6));
    expect(otherBytes(), settledBytes,
        reason: 'the ${other.name} stream stopped sending');
  }

  /// Times the press at [since] until [station] plays from its stream,
  /// within [within]: when the player had it, loaded it and played it, and
  /// the requests in between. Looks every 10 ms.
  Future<StartTiming> timeStart(
    String label,
    FakeStation station, {
    required DateTime since,
    Duration within = const Duration(seconds: 20),
  }) async {
    final timing = StartTiming(label, pressedAt: since);
    final end = since.add(within);
    while (timing.playing == null) {
      final now = DateTime.now();
      if (now.isAfter(end)) {
        fail('$label: ${station.title} did not play within '
            '${within.inSeconds}s; ${timing.summary}; ${describe()}');
      }
      if (timing.shown == null &&
          audio.currentStation.value?.slug == station.slug) {
        timing.shown = timing.since(now);
      }
      if (_isPlaying(station) &&
          server.mediaBytesSent(station, since: since) > 0) {
        timing.playing = timing.since(now);
      }
      await (_onScreen
          ? tester.pump(const Duration(milliseconds: 10))
          : Future<void>.delayed(const Duration(milliseconds: 10)));
    }
    final events = audio.recentStreamEvents.value
        .where((e) => !e.timestamp.isBefore(since));
    DateTime? last(StreamEventKind kind) =>
        events.where((e) => e.kind == kind).firstOrNull?.timestamp;
    final attemptAt = last(StreamEventKind.attempt);
    final loadedAt = last(StreamEventKind.loaded);
    if (attemptAt != null) timing.loadStarted = timing.since(attemptAt);
    if (loadedAt != null) timing.loaded = timing.since(loadedAt);
    final playingAt = since.add(timing.playing!);
    final untilPlaying = [
      for (final r in server.requests)
        if (!r.at.isBefore(since) && !r.at.isAfter(playingAt)) r,
    ];
    timing.requests = [
      for (final r in untilPlaying)
        if (r.isMedia && r.station == station.slug) r,
    ];
    timing.otherRequests = [
      for (final r in untilPlaying)
        if (!r.isMedia && r.origin != Origin.internetProbe) r,
    ];
    return timing;
  }

  bool _isPlaying(FakeStation station) {
    final state = audio.playbackState.value;
    return audio.currentStation.value?.slug == station.slug &&
        state.playing &&
        state.processingState.name == 'ready';
  }

  /// How far the player has played its source: the native player's last
  /// position, moved on by the time since while it plays and is ready, as
  /// just_audio computes it. Unlike `AudioPlayer.position` it is not
  /// clamped to the duration, which iOS gives as zero for an endless MP3
  /// stream; a stall still stops it, as the player then reports buffering.
  Duration get _renderedPosition {
    final player = audio.player;
    final event = player.playbackEvent;
    final ready = player.processingState.name == 'ready';
    if (!player.playing || !ready) return event.updatePosition;
    return event.updatePosition +
        DateTime.now().difference(event.updateTime) * player.speed;
  }

  /// Expects the player's position to move by most of [duration], live,
  /// over [duration]: the audio really plays, without stalls.
  Future<void> expectAudioAdvances(Duration duration) async {
    final from = _renderedPosition;
    await pumpFor(duration);
    final advanced = _renderedPosition - from;
    expect(advanced, greaterThanOrEqualTo(duration * 0.7),
        reason: 'audio played for ${duration.inSeconds}s '
            '(advanced ${advanced.inMilliseconds} ms); ${describe()}');
  }

  /// Expects silence: no audio rendered for [duration], and, on the screen,
  /// the mini player offers to play.
  Future<void> expectSilent({
    Duration duration = const Duration(seconds: 3),
  }) async {
    final from = _renderedPosition;
    await pumpFor(duration);
    final advanced = _renderedPosition - from;
    expect(advanced, lessThan(const Duration(milliseconds: 500)),
        reason: 'no audio plays; ${describe()}');
    if (!_seen) return;
    expect(
      find.descendant(
          of: _miniPlayer, matching: find.byIcon(Icons.play_arrow_rounded)),
      findsOneWidget,
      reason: 'the mini player offers to play',
    );
  }

  // ── Time ───────────────────────────────────────────────────────────────

  /// Lets [duration] of real time pass, drawing frames while the app is on
  /// the screen.
  Future<void> pumpFor(Duration duration) async {
    final end = DateTime.now().add(duration);
    while (DateTime.now().isBefore(end)) {
      await _tick();
    }
  }

  static const _tickInterval = Duration(milliseconds: 200);

  Future<void> _tick() => _onScreen
      ? tester.pump(_tickInterval)
      : Future<void>.delayed(_tickInterval);

  /// Draws frames until [condition] holds, failing after [timeout].
  Future<void> waitFor(
    bool Function() condition, {
    required String reason,
    Duration timeout = const Duration(seconds: 20),
  }) async {
    final end = DateTime.now().add(timeout);
    while (!condition()) {
      if (DateTime.now().isAfter(end)) {
        fail('Timed out after ${timeout.inSeconds}s waiting for $reason; '
            '${describe()}');
      }
      await _tick();
    }
  }

  /// The player's state, for failure messages.
  String describe() {
    final state = audio.playbackState.value;
    final recent = server.requests.reversed
        .take(6)
        .map((r) => '${r.path} (${r.bytesSent} B)')
        .join(', ');
    final rows = find
        .byWidgetPredicate((w) =>
            w.key is ValueKey<String> &&
            (w.key! as ValueKey<String>).value.startsWith('station-'))
        .evaluate()
        .map((e) => (e.widget.key! as ValueKey<String>).value)
        .join(',');
    return 'rows on screen: [$rows] '
        'station=${audio.currentStation.value?.slug} '
        'playing=${state.playing} state=${state.processingState.name} '
        'position=$_renderedPosition '
        'duration=${audio.player.playbackEvent.duration} '
        'player=${audio.player.processingState.name}/'
        '${audio.player.playing ? 'playing' : 'paused'} '
        'buffered=${audio.player.bufferedPosition} '
        'network=${network.status.value.name} recent requests: $recent';
  }
}

/// How long a video took to start after a tap.
class VideoStart {
  const VideoStart({
    required this.opened,
    required this.firstFrame,
    required this.moving,
    required this.longestUiStall,
  });

  /// Until the app handed the video to its player: the app's own part.
  final Duration opened;

  /// Until the player showed its first frame.
  final Duration firstFrame;

  /// Until its picture and sound moved on by 300 ms.
  final Duration moving;

  /// The longest the app went without taking a tap meanwhile.
  final Duration longestUiStall;

  @override
  String toString() => 'opened ${opened.inMilliseconds} ms, '
      'first frame ${firstFrame.inMilliseconds} ms, '
      'moving ${moving.inMilliseconds} ms, '
      'longest UI stall ${longestUiStall.inMilliseconds} ms';
}

/// A test that drives the app: it opens it, runs [body] and leaves it
/// silent on a healthy network for the next test.
void e2eTest(
  String description,
  Future<void> Function(RadioApp app) body, {
  required FakeRadioServer Function() server,
  Future<void> Function()? beforeLaunch,
  bool withoutScreen = false,
  Timeout timeout = const Timeout(Duration(minutes: 3)),
  bool skip = false,
}) {
  testWidgets(skip: skip, description, (tester) async {
    RadioApp.captureBindingErrorHandler();
    _narrowTo(_e2eWidth, tester.view);
    // The TV's station page rests 5 s after a press on its buttons: a test
    // waits on it longer. The tests of that rest put the 5 s back.
    TvIdleLayer.onPlayerDelay = const Duration(minutes: 1);
    final app = await RadioApp.open(tester, server(),
        beforeLaunch: beforeLaunch, withoutScreen: withoutScreen);
    try {
      await body(app);
    } finally {
      await app.reset();
    }
  }, timeout: timeout);
}

/// `--dart-define=E2E_WIDTH=375`: the screen's width, in logical pixels,
/// for a run on a phone narrower than the simulator; 0 keeps its own.
const _e2eWidth = int.fromEnvironment('E2E_WIDTH');

void _narrowTo(int width, TestFlutterView view) {
  if (width <= 0) return;
  view.physicalSize =
      Size(width * view.devicePixelRatio, view.physicalSize.height);
  addTearDown(view.resetPhysicalSize);
}
