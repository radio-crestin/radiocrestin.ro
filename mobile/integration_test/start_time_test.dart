import 'package:flutter/foundation.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';

import 'harness/fake_radio_server.dart';
import 'harness/network_conditions.dart';
import 'harness/radio_app.dart';
import 'harness/start_timing.dart';
import 'harness/station_catalog.dart';

/// How long a press takes to play a station: a report, not a check.
///
/// Prints `[START]` lines (each press's steps and its stream's requests,
/// then the median per kind of press). Two stations play the real origin's
/// HLS through the fake server, so this run needs the internet; the
/// others play the fake origin at about the real one's round trip.
///
///     flutter test integration_test/start_time_test.dart -d <device> \
///       | grep START
void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();

  final realOne = Stations.bySlug('e2e-filler-5');
  final realTwo = Stations.bySlug('e2e-filler-6');
  const origin = 'https://hls.radiocrestin.ro/hls';

  late FakeRadioServer server;
  setUpAll(() async {
    server = await FakeRadioServer.start();
    server.relayedHls[realOne.slug] =
        Uri.parse('$origin/radio-calea-spre-cer-biblia/');
    server.relayedHls[realTwo.slug] =
        Uri.parse('$origin/radio-calea-spre-cer-popular/');
  });
  tearDownAll(() => server.close());

  final timings = <StartTiming>[];
  tearDownAll(() => startReport(timings).forEach(debugPrint));

  void test(String description, Future<void> Function(RadioApp app) body) =>
      e2eTest(description, (app) async {
        // The real origin answers its first byte in ~80 ms from here.
        server.conditions.set(
          const Link(latency: Duration(milliseconds: 60)),
          origins: [Origin.hls, Origin.mp3],
        );
        await body(app);
      }, server: () => server, timeout: const Timeout(Duration(minutes: 6)));

  /// Presses with [press], times [station] until it plays, and lets it
  /// play a moment.
  Future<void> time(
    RadioApp app,
    String label,
    FakeStation station,
    Future<DateTime> Function() press,
  ) async {
    final timing =
        await app.timeStart(label, station, since: await press());
    timings.add(timing);
    debugPrint(timing.summary);
    timing.trace.forEach(debugPrint);
    await app.pumpFor(const Duration(seconds: 2));
  }

  test('a tap starts a station, and another tap switches to the next',
      (app) async {
    for (var round = 0; round < 3; round++) {
      await app.audio.stop();
      await app.pumpFor(const Duration(seconds: 1));
      await time(app, 'tap HLS from silence', Stations.alpha,
          () => app.tapStation(Stations.alpha));
      await time(app, 'switch HLS to HLS', Stations.beta,
          () => app.tapStation(Stations.beta));
      await time(app, 'switch HLS to MP3', Stations.gamma,
          () => app.tapStation(Stations.gamma));
      await time(app, 'switch MP3 to real HLS', realOne,
          () => app.tapStation(realOne));
      await time(app, 'switch real HLS to real HLS', realTwo,
          () => app.tapStation(realTwo));
    }
    await app.audio.stop();
    await app.pumpFor(const Duration(seconds: 1));
    await time(app, 'tap real HLS from silence', realOne,
        () => app.tapStation(realOne));
  });

  test("the full player's next button plays the next station", (app) async {
    await app.expectPlaying(Stations.alpha,
        since: await app.tapStation(Stations.alpha));
    await app.openFullPlayer();
    for (var press = 0; press < 4; press++) {
      final current = app.currentStation;
      final next = Stations.bySlug(app.audio.stationDataService
          .getNextStation(current.slug)!
          .slug);
      await time(app, 'next button', next,
          () => app.tapTooltip('Stația următoare'));
    }
  });

  test('five quick presses of next or previous play the last station',
      (app) async {
    await app.expectPlaying(Stations.alpha,
        since: await app.tapStation(Stations.alpha));
    await app.openFullPlayer();
    final stations = app.audio.stationDataService;
    // From Alpha, five nexts land on a real origin station and five more on
    // a test one; five previous, twice, come back. A third run of nexts
    // would reach the TV channels, whose full player has no next button.
    // For more rounds, run the test again.
    for (final forward in [true, true, false, false]) {
      final from = DateTime.now();
      var target = app.currentStation;
      late DateTime lastPress;
      for (var press = 0; press < 5; press++) {
        final step = forward
            ? stations.getNextStation(target.slug)
            : stations.getPreviousStation(target.slug);
        target = Stations.bySlug(step!.slug);
        lastPress = await app.tapTooltip(
            forward ? 'Stația următoare' : 'Stația anterioară');
        await app.pumpFor(const Duration(milliseconds: 200));
      }
      final real = {realOne.slug, realTwo.slug}.contains(target.slug);
      final origin = real ? 'real' : 'test';
      final timing = await app.timeStart(
          '5 quick presses, to $origin HLS, from the last', target,
          since: lastPress);
      timings.add(timing);
      final loadedStations = {
        for (final r in server.requests)
          if (r.isMedia && !r.at.isBefore(from)) r.station,
      };
      debugPrint('${timing.summary}; streams requested: $loadedStations');
      await app.pumpFor(const Duration(seconds: 2));
    }
  });
}
