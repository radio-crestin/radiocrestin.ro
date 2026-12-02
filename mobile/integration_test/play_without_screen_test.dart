import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';

import 'harness/fake_radio_server.dart';
import 'harness/radio_app.dart';
import 'harness/station_catalog.dart';

/// A play from outside the app before any station is chosen: Android Auto's
/// "start music automatically" as the car connects, a headset's button or
/// Android's media controls, with the app started for its player alone.
/// Its own file, as the app launches once per process (README.md next to
/// this file).
void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();

  late FakeRadioServer server;
  setUpAll(() async => server = await FakeRadioServer.start());
  tearDownAll(() => server.close());

  e2eTest(
    'a play from the car before any station is chosen plays the last one',
    server: () => server,
    withoutScreen: true,
    beforeLaunch: () => RadioApp.leaveLastStation(Stations.beta),
    skip: !Platform.isAndroid,
    (app) async {
      await app.waitForLaunchWithoutScreen();
      // Before 1.6.2 the session reported playing over silence, and the
      // car, seeing it playing, didn't start the last station either.
      final playedAt = app.pressPlayOutsideApp();
      await app.expectPlaying(Stations.beta, since: playedAt);

      // Paused in the car, then opened on the phone: it stays paused on
      // that station, though "start the last station" is on.
      await app.pressPauseOutsideApp();
      await app.showApp();
      await app.expectSilent(duration: const Duration(seconds: 5));
      expect(app.currentStation, Stations.beta,
          reason: 'the paused station stays chosen');
    },
  );
}
