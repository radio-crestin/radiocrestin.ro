import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';

import 'harness/fake_radio_server.dart';
import 'harness/radio_app.dart';
import 'harness/station_catalog.dart';

/// A launch without a screen, then the listener opening the app. Android
/// starts the app for its player alone when Bluetooth, Android Auto or its
/// media controls bind the player's service, right after an install with
/// Bluetooth on, for example. Its own file, as the app launches once per
/// process (README.md next to this file).
void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();

  late FakeRadioServer server;
  setUpAll(() async => server = await FakeRadioServer.start());
  tearDownAll(() => server.close());

  e2eTest(
    'without a screen the last station waits for the app to open',
    server: () => server,
    withoutScreen: true,
    beforeLaunch: () => RadioApp.leaveLastStation(Stations.beta),
    skip: !Platform.isAndroid,
    (app) async {
      await app.waitForLaunchWithoutScreen();
      // Before 1.6.2 the last station started here, on its own, though
      // nobody opened the app.
      await app.expectSilent(duration: const Duration(seconds: 8));
      expect(app.audio.currentStation.valueOrNull, isNull,
          reason: 'no station is chosen without a screen');

      final openedAt = DateTime.now();
      await app.showApp();
      await app.expectPlaying(Stations.beta, since: openedAt);
    },
  );
}
