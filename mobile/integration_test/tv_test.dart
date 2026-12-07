import 'dart:async';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:integration_test/integration_test.dart';
import 'package:radio_crestin/services/home_display.dart';
import 'package:radio_crestin/services/playlist_controller.dart';
import 'package:radio_crestin/tv/ambient/tv_resting_screens.dart';
import 'package:radio_crestin/tv/home/tv_station_tile.dart';
import 'package:radio_crestin/tv/player/tv_player_pane.dart';
import 'package:radio_crestin/tv/tv_theme.dart';
import 'package:radio_crestin/tv/pages/tv_settings.dart';
import 'package:radio_crestin/tv/player/tv_lyrics_page.dart';
import 'package:radio_crestin/tv/player/tv_playlist_scrubber.dart';
import 'package:radio_crestin/tv/widgets/tv_circle_button.dart';
import 'package:radio_crestin/tv/widgets/tv_sheet.dart';
import 'package:radio_crestin/tv/widgets/tv_youtube_search_sheet.dart';
import 'package:url_launcher/url_launcher.dart';

import 'harness/fake_radio_server.dart';
import 'harness/radio_app.dart';
import 'harness/station_catalog.dart';

/// The Android TV app, driven with the remote. Its own file, run on an
/// Android TV emulator (`flutter test integration_test/tv_test.dart -d
/// <atv id>`): the TV launches its own screen, not the phone's.
void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();

  late FakeRadioServer server;
  setUpAll(() async => server = await FakeRadioServer.start());
  tearDownAll(() => server.close());

  void test(String description, Future<void> Function(RadioApp app) body) =>
      e2eTest(description, body, server: () => server);

  PlaylistController playlist() => GetIt.instance<PlaylistController>();

  Future<void> expectPlays(RadioApp app, FakeStation station,
      {required DateTime since}) {
    return app.waitFor(
      () =>
          app.audio.currentStation.valueOrNull?.slug == station.slug &&
          app.audio.playbackState.value.playing &&
          (station.isPlaylist ||
              server.mediaBytesSent(station, since: since) > 0),
      reason: '${station.title} to play',
      timeout: const Duration(seconds: 30),
    );
  }

  String? focusedButton(RadioApp app) => app.focusedIn<TvCircleButton>()?.label;

  group('Lyrics', () {
    test('the lyrics button opens the heard song\'s lyrics, Back closes them',
        (app) async {
      final pressedAt = await app.pressCard(Stations.beta);
      await expectPlays(app, Stations.beta, since: pressedAt);
      // Up from the rows: the player's buttons; the lyrics come after the
      // like and the dislike.
      await app.pressRemote(LogicalKeyboardKey.arrowUp);
      await app.pressRemoteUntil(
          LogicalKeyboardKey.arrowRight, () => focusedButton(app) == 'Versuri',
          reason: 'the focus to reach the lyrics button');
      await app.pressRemote(LogicalKeyboardKey.select);

      final firstLine = StationCatalog.lyricLines(Stations.beta).first;
      await app.waitFor(
        () =>
            find.byType(TvSyncedLyrics).evaluate().isNotEmpty &&
            find.text(firstLine).evaluate().isNotEmpty,
        reason: 'the synced lyrics to show',
      );
      // Down moves through the lines; the song keeps playing.
      await app.pressRemote(LogicalKeyboardKey.arrowDown);
      expect(app.audio.playbackState.value.playing, isTrue,
          reason: app.describe());
      // Left reaches "Gata" under the song, Right goes back to the words.
      await app.pressRemote(LogicalKeyboardKey.arrowLeft);
      expect(app.focusedLabel, 'Gata', reason: app.describe());
      await app.pressRemote(LogicalKeyboardKey.arrowRight);
      expect(app.focusedIn<TvSyncedLyrics>(), isNotNull,
          reason: 'Right from "Gata" goes back to the words');

      await app.tester.binding.handlePopRoute();
      await app.waitFor(
        () =>
            find.byType(TvLyricsPage).evaluate().isEmpty &&
            focusedButton(app) == 'Versuri',
        reason: 'Back to close the lyrics, the focus on their button',
      );

      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(() => app.focusedIn<TvSyncedLyrics>() != null,
          reason: 'the lyrics to open again, on their words');
      await app.pressRemote(LogicalKeyboardKey.arrowLeft);
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(
        () =>
            find.byType(TvLyricsPage).evaluate().isEmpty &&
            focusedButton(app) == 'Versuri',
        reason: '"Gata" to close the lyrics',
      );
    });

    test('a song without lyrics has no lyrics button in reach', (app) async {
      final pressedAt = await app.pressCard(Stations.alpha);
      await expectPlays(app, Stations.alpha, since: pressedAt);
      await app.pressRemote(LogicalKeyboardKey.arrowUp);
      await app.pressRemoteUntil(LogicalKeyboardKey.arrowRight,
          () => focusedButton(app) == 'Nu îmi place',
          reason: 'the focus to reach the dislike button');
      await app.pressRemote(LogicalKeyboardKey.arrowRight);
      expect(focusedButton(app), 'Melodii recente',
          reason: 'the empty lyrics place takes no focus: Right goes on to '
              'the corner');
    });
  });

  group('Melodii recente', () {
    /// When the song in focus in the list started.
    DateTime? focusedSongStart(RadioApp app) => StationCatalog.historySongStart(
        app.focusedLabel?.split(',').first ?? '');

    test('a station with no songs before says so, and Back closes the list',
        (app) async {
      final pressedAt = await app.pressCard(Stations.alpha);
      await expectPlays(app, Stations.alpha, since: pressedAt);
      await app.pressRemote(LogicalKeyboardKey.arrowUp);
      await app.pressRemoteUntil(LogicalKeyboardKey.arrowRight,
          () => focusedButton(app) == 'Melodii recente',
          reason: 'the focus to reach "Melodii recente"', presses: 12);
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(
          () => find.text('Nu sunt date disponibile').evaluate().isNotEmpty,
          reason: 'the empty list to say so');
      await app.tester.binding.handlePopRoute();
      await app.waitFor(
        () =>
            find.byType(TvSheetPanel).evaluate().isEmpty &&
            focusedButton(app) == 'Melodii recente',
        reason: 'Back to close the list',
      );
    });

    test(
        'a song\'s YouTube search opens over the list and comes back to it; '
        'going down, the list runs back an hour at a time to the end of the '
        'station\'s history', (app) async {
      final pressedAt = await app.pressCard(Stations.delta);
      await expectPlays(app, Stations.delta, since: pressedAt);
      await app.pressRemote(LogicalKeyboardKey.arrowUp);
      await app.pressRemoteUntil(LogicalKeyboardKey.arrowRight,
          () => focusedButton(app) == 'Melodii recente',
          reason: 'the focus to reach "Melodii recente"');
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(() => focusedSongStart(app) != null,
          reason: 'the list to open on its newest song');
      expect(DateTime.now().difference(focusedSongStart(app)!),
          lessThan(const Duration(minutes: 20)),
          reason: 'the newest song first');
      expect(find.text('Gata'), findsNothing,
          reason: 'the list has no "Gata": Back closes it');

      // The YouTube search over the list, and back to the same song.
      await app.pressRemote(LogicalKeyboardKey.arrowDown);
      final chosen = app.focusedLabel;
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(
          () => find.byType(TvYoutubeSearchSheet).evaluate().isNotEmpty,
          reason: 'the song\'s YouTube search to open');
      expect(find.byType(TvSheetPanel), findsOneWidget,
          reason: 'the list stays open under it');
      await app.tester.binding.handlePopRoute();
      await app.waitFor(
        () =>
            find.byType(TvYoutubeSearchSheet).evaluate().isEmpty &&
            app.focusedLabel == chosen,
        reason: 'Back to come back to the list, on the same song',
      );

      // Down to the end: older hours come in under the last song.
      String? before;
      var stillFor = 0;
      for (var n = 0; n < 200 && stillFor < 15; n++) {
        await app.pressRemote(LogicalKeyboardKey.arrowDown);
        final label = app.focusedLabel;
        if (label == before) {
          stillFor++;
          await app.tester.pump(const Duration(milliseconds: 300));
        } else {
          stillFor = 0;
        }
        before = label;
      }
      final oldest = focusedSongStart(app);
      expect(oldest, isNotNull, reason: app.describe());
      final age = DateTime.now().difference(oldest!);
      expect(age,
          greaterThan(StationCatalog.historyDepth - const Duration(minutes: 5)),
          reason: 'the list to reach the oldest song, $age ago');
      expect(
          find.descendant(
              of: find.byType(TvSheetPanel),
              matching: find.byType(CircularProgressIndicator)),
          findsNothing,
          reason: 'empty hours further back end the list, no spinner left');

      await app.tester.binding.handlePopRoute();
      await app.waitFor(
        () =>
            find.byType(TvSheetPanel).evaluate().isEmpty &&
            focusedButton(app) == 'Melodii recente',
        reason: 'Back to close the list',
      );
    });
  });

  group('Moving around the player', () {
    test(
        'a station played from the third row: that row rests under the '
        'player, and Down goes back to it', (app) async {
      await app.pressRemoteUntil(
          LogicalKeyboardKey.arrowDown, () => app.focusedCardSlug != null,
          reason: 'the focus to reach the rows', presses: 3);
      await app.pressRemote(LogicalKeyboardKey.arrowDown);
      await app.pressRemote(LogicalKeyboardKey.arrowDown);
      final slug = app.focusedCardSlug;
      expect(slug, isNotNull, reason: 'a card of the third row in focus');
      final playedAt = DateTime.now();
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(
          () =>
              app.audio.currentStation.valueOrNull?.slug == slug &&
              app.audio.playbackState.value.playing,
          reason: 'the third row\'s station to play',
          timeout: const Duration(seconds: 30));
      expect(DateTime.now().difference(playedAt),
          lessThan(const Duration(seconds: 30)));
      expect(focusedButton(app), anyOf('Pauză', 'Redă'),
          reason: 'the press on the card brings the focus up to play');

      // Its cards where the first row's stand at rest: the top half under
      // the player.
      const restingCardsTop = TvPlayerPane.height +
          TvLook.rowTitleHeight +
          TvLook.rowTitleGap +
          TvLook.rowFocusRoom;
      bool restsUnderPlayer() => find
              .byWidgetPredicate(
                  (w) => w is TvStationTile && w.station.slug == slug)
              .evaluate()
              .any((e) {
            final top = app.tester.getTopLeft(find.byWidget(e.widget)).dy;
            return (top - restingCardsTop).abs() < 6;
          });
      await app.waitFor(restsUnderPlayer,
          reason: 'the third row to rest under the player');

      await app.pressRemote(LogicalKeyboardKey.arrowDown);
      expect(app.focusedCardSlug, slug,
          reason: 'Down from the player goes back to the third row, on the '
              'card that was played');

      await app.pressRemote(LogicalKeyboardKey.arrowUp);
      expect(app.focusedCardSlug, isNotNull,
          reason: 'Up from the third row goes to the row over it, not to '
              'play');
    });

    test(
        'Up from the first row goes to play, whichever button had the '
        'focus', (app) async {
      final pressedAt = await app.pressCard(Stations.alpha);
      await expectPlays(app, Stations.alpha, since: pressedAt);
      await app.pressRemote(LogicalKeyboardKey.arrowRight);
      expect(focusedButton(app), 'Postul următor', reason: app.describe());
      await app.pressRemote(LogicalKeyboardKey.arrowDown);
      expect(app.focusedCardSlug, isNotNull,
          reason: 'Down from the buttons reaches the first row');
      await app.pressRemote(LogicalKeyboardKey.arrowUp);
      expect(focusedButton(app), 'Pauză',
          reason: 'Up from the first row goes back to play');
    });

    test(
        'Right past the last button reaches the corner, Up does not; Down '
        'from the corner comes back to play', (app) async {
      final pressedAt = await app.pressCard(Stations.alpha);
      await expectPlays(app, Stations.alpha, since: pressedAt);
      await app.pressRemote(LogicalKeyboardKey.arrowUp);
      expect(focusedButton(app), isNotNull,
          reason: 'Up from the rows reaches the buttons');

      await app.pressRemote(LogicalKeyboardKey.arrowUp);
      expect(focusedButton(app), isNot('Melodii recente'),
          reason: 'Up from the buttons no longer reaches the corner');

      await app.pressRemoteUntil(LogicalKeyboardKey.arrowRight,
          () => focusedButton(app) == 'Melodii recente',
          reason: 'Right past the last button to reach the corner');
      await app.pressRemote(LogicalKeyboardKey.arrowRight);
      expect(focusedButton(app), 'Adaugă la favorite', reason: app.describe());

      await app.pressRemote(LogicalKeyboardKey.arrowDown);
      expect(focusedButton(app), anyOf('Pauză', 'Redă'),
          reason: 'Down from the corner comes back to play');
    });
  });

  group('Settings', () {
    /// From the rows up to the corner's Settings, and its menu open.
    Future<void> openSettingsMenu(RadioApp app) async {
      final pressedAt = await app.pressCard(Stations.alpha);
      await expectPlays(app, Stations.alpha, since: pressedAt);
      await app.pressRemote(LogicalKeyboardKey.arrowUp);
      await app.pressRemoteUntil(
          LogicalKeyboardKey.arrowRight, () => focusedButton(app) == 'Setări',
          reason: 'the focus to reach Settings', presses: 12);
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(() => app.focusedLabel == 'Somn',
          reason: 'the menu to open on its first item');
    }

    Future<void> openSettingsPage(RadioApp app) async {
      await openSettingsMenu(app);
      await app.pressRemoteUntil(LogicalKeyboardKey.arrowDown,
          () => app.focusedLabel == 'Toate setările',
          reason: 'the menu to reach "Toate setările"', presses: 4);
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(() => find.byType(TvSettings).evaluate().isNotEmpty,
          reason: 'Settings to open');
    }

    test('the menu ends with "Înapoi", which closes it', (app) async {
      await openSettingsMenu(app);
      expect(find.text('Ecran întunecat'), findsNothing,
          reason: 'the darker screen is no longer a mode of its own');
      await app.pressRemoteUntil(
          LogicalKeyboardKey.arrowDown, () => app.focusedLabel == 'Înapoi',
          reason: 'the menu\'s last item to be "Înapoi"', presses: 5);
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(() => focusedButton(app) == 'Setări',
          reason: '"Înapoi" to close the menu');
    });

    test(
        'Left from the rows reaches "Înapoi" and Right comes back to the '
        'row; "Înapoi" closes Settings', (app) async {
      await openSettingsPage(app);
      await app.pressRemote(LogicalKeyboardKey.arrowDown);
      final row = app.focusedLabel;
      expect(row, isNotNull, reason: app.describe());

      await app.pressRemote(LogicalKeyboardKey.arrowLeft);
      expect(app.focusedLabel, 'Înapoi',
          reason: 'Left reaches "Înapoi", Settings stay open');
      expect(find.byType(TvSettings), findsOneWidget);
      await app.pressRemote(LogicalKeyboardKey.arrowRight);
      expect(app.focusedLabel, row,
          reason: 'Right from "Înapoi" comes back to the same row');

      await app.pressRemote(LogicalKeyboardKey.arrowLeft);
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(
        () =>
            find.byType(TvSettings).evaluate().isEmpty &&
            focusedButton(app) == 'Setări',
        reason: '"Înapoi" to close Settings, the focus back on its button',
      );
    });

    test(
        'a section opens in its own modal, its choices over it, and '
        '"Gata" closes it', (app) async {
      await openSettingsPage(app);
      await app.pressRemoteUntil(LogicalKeyboardKey.arrowDown,
          () => app.focusedLabel?.startsWith('Ecran de redare') ?? false,
          reason: 'the focus to reach "Ecran de redare"', presses: 6);
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(
          () => app.focusedLabel?.startsWith('Pornește după') ?? false,
          reason: 'the section to open on "Pornește după"');

      await app.pressRemote(LogicalKeyboardKey.select);
      await app.pressRemoteUntil(
          LogicalKeyboardKey.arrowUp, () => app.focusedLabel == '30 s',
          reason: 'the choices to offer 30 s', presses: 8);
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(() => app.focusedLabel == 'Pornește după, 30 s',
          reason: 'the choice to close back onto the section, which shows '
              'it');

      await app.pressRemoteUntil(
          LogicalKeyboardKey.arrowDown, () => app.focusedLabel == 'Gata',
          reason: 'the section to end with "Gata"', presses: 4);
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(() => app.focusedLabel == 'Ecran de redare, 30 s',
          reason: '"Gata" to close the section, back on its row');
    });
  });

  group('Posturi afișate', () {
    Future<void> openSettingsPage(RadioApp app) async {
      final pressedAt = await app.pressCard(Stations.alpha);
      await expectPlays(app, Stations.alpha, since: pressedAt);
      await app.pressRemote(LogicalKeyboardKey.arrowUp);
      await app.pressRemoteUntil(
          LogicalKeyboardKey.arrowRight, () => focusedButton(app) == 'Setări',
          reason: 'the focus to reach Settings', presses: 12);
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.pressRemoteUntil(LogicalKeyboardKey.arrowDown,
          () => app.focusedLabel == 'Toate setările',
          reason: 'the menu to reach "Toate setările"', presses: 5);
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(() => find.byType(TvSettings).evaluate().isNotEmpty,
          reason: 'Settings to open');
    }

    /// From Settings' rows: "Posturi afișate" set to [mode], then its
    /// station list opened, on its first station.
    Future<void> chooseAndOpenList(RadioApp app, String mode) async {
      await app.pressRemoteUntil(LogicalKeyboardKey.arrowDown,
          () => app.focusedLabel == 'Posturi afișate, Toate',
          reason: 'the focus to reach "Posturi afișate"', presses: 4);
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(
          () => app.focusedLabel == 'Ce posturi se văd, Toate',
          reason: 'the section to open on its first row');
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(() => app.focusedLabel == 'Toate',
          reason: 'the choices to open on the chosen one');
      await app.pressRemoteUntil(
          LogicalKeyboardKey.arrowDown, () => app.focusedLabel == mode,
          reason: 'the choices to offer "$mode"', presses: 3);
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(
          () => app.focusedLabel == 'Ce posturi se văd, $mode',
          reason: 'the choice to close back onto the section');
      await app.pressRemote(LogicalKeyboardKey.arrowDown);
      expect(app.focusedLabel, startsWith('Alege posturile'),
          reason: app.describe());
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(
          () => app.focusedLabel?.startsWith('E2E Alpha, ') ?? false,
          reason: 'the list to open on its first station, by name');
    }

    /// Marks [station] in the open list.
    Future<void> mark(RadioApp app, FakeStation station, String marked) async {
      await app.pressRemoteUntil(LogicalKeyboardKey.arrowDown,
          () => app.focusedLabel?.startsWith('${station.title}, ') ?? false,
          reason: 'the focus to reach ${station.title}', presses: 16);
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(
          () => app.focusedLabel == '${station.title}, $marked',
          reason: '${station.title} to be marked "$marked"');
    }

    /// Back closes the list (it has no "Gata"), "Gata" the section, Back
    /// Settings.
    Future<void> closeAll(RadioApp app) async {
      await app.tester.binding.handlePopRoute();
      await app.waitFor(
          () => app.focusedLabel?.startsWith('Alege posturile') ?? false,
          reason: 'Back to close the list, back on its row');
      await app.pressRemoteUntil(
          LogicalKeyboardKey.arrowDown, () => app.focusedLabel == 'Gata',
          reason: 'the section to end with "Gata"', presses: 3);
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.tester.binding.handlePopRoute();
      await app.waitFor(() => find.byType(TvSettings).evaluate().isEmpty,
          reason: 'Settings to close');
    }

    Set<String> cardSlugs() => {
          for (final tile in find
              .byType(TvStationTile)
              .evaluate()
              .map((e) => e.widget as TvStationTile))
            tile.station.slug as String,
        };

    test(
        '"Ascunde unele" takes a station out of the rows, Favorite '
        'included, and it stays a favorite', (app) async {
      final data = app.audio.stationDataService;
      final beta = data.stations.value
          .firstWhere((s) => s.slug == Stations.beta.slug);
      await app.audio.setStationIsFavorite(beta, true);
      try {
        await app.waitFor(() => cardSlugs().contains(Stations.beta.slug),
            reason: 'Beta to show in "Favorite"');
        await openSettingsPage(app);
        await chooseAndOpenList(app, 'Ascunde unele');
        await mark(app, Stations.beta, 'ascuns');
        await closeAll(app);

        expect(data.hiddenStationSlugs.value, [Stations.beta.slug]);
        await app.waitFor(() => !cardSlugs().contains(Stations.beta.slug),
            reason: 'Beta to leave every row; ${app.describe()}');
        expect(data.favoriteStationSlugs.value, contains(Stations.beta.slug),
            reason: 'Beta stays a favorite, out of sight');
        expect(data.getNextStation(Stations.alpha.slug)?.slug,
            isNot(Stations.beta.slug));
      } finally {
        await app.audio.setStationIsFavorite(beta, false);
      }
    });

    test('"Doar unele" leaves only the chosen stations in the rows',
        (app) async {
      await openSettingsPage(app);
      await chooseAndOpenList(app, 'Doar unele');
      expect(find.text('Niciun post ales, așa că se văd toate.'),
          findsOneWidget,
          reason: 'an empty choice says that every station shows');
      await mark(app, Stations.alpha, 'ales');
      await mark(app, Stations.gamma, 'ales');
      await closeAll(app);

      await app.waitFor(
          () =>
              cardSlugs().isNotEmpty &&
              cardSlugs().every((slug) =>
                  slug == Stations.alpha.slug || slug == Stations.gamma.slug),
          reason: 'only Alpha and Gamma in the rows; ${cardSlugs()}');
      // Not awaited: it resolves when playback stops, and the reset after
      // the test cancels it.
      app.audio.skipToNext().ignore();
      await app.waitFor(
          () => app.audio.currentStation.valueOrNull?.slug ==
              Stations.gamma.slug,
          reason: 'next to play the only other station shown, Gamma');
    });

    /// Presses the row whose label starts with [row], then [choice] among
    /// its choices, which close back onto the row.
    Future<void> choose(RadioApp app, String row, String choice) async {
      await app.pressRemoteUntil(LogicalKeyboardKey.arrowDown,
          () => app.focusedLabel?.startsWith('$row, ') ?? false,
          reason: 'the focus to reach "$row"', presses: 6);
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(() => app.focusedLabel != null &&
              !app.focusedLabel!.startsWith('$row, '),
          reason: 'the choices of "$row" to open');
      await app.pressRemoteUntil(
          LogicalKeyboardKey.arrowDown, () => app.focusedLabel == choice,
          reason: '"$row" to offer "$choice"', presses: 4);
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(() => app.focusedLabel == '$row, $choice',
          reason: 'the choice to close back onto "$row"');
    }

    test(
        '"Grilă" with "Doar Pentru tine" leaves one category, in lines of '
        'cards', (app) async {
      await openSettingsPage(app);
      await choose(app, 'Aranjare', 'Grilă');
      await app.pressRemoteUntil(LogicalKeyboardKey.arrowDown,
          () => app.focusedLabel == 'Categorii, Toate',
          reason: 'the focus to reach "Categorii"', presses: 2);
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(
          () => app.focusedLabel == 'Ce categorii se văd, Toate',
          reason: 'the section to open on its first row');
      await choose(app, 'Ce categorii se văd', 'Doar Pentru tine');
      await app.pressRemoteUntil(
          LogicalKeyboardKey.arrowDown, () => app.focusedLabel == 'Gata',
          reason: 'the section to end with "Gata"', presses: 3);
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.tester.binding.handlePopRoute();
      await app.waitFor(() => find.byType(TvSettings).evaluate().isEmpty,
          reason: 'Settings to close');

      final display = app.audio.stationDataService.homeDisplay.value;
      expect(display.layout, HomeLayout.grid);
      expect(display.categories, HomeCategories.forYouOnly);
      // One category, "Pentru tine", in lines: Down from its first line
      // reaches stations of the next line, where a row would hold them all
      // and Down would go nowhere.
      final tiles = [
        for (final element in find.byType(TvStationTile).evaluate())
          (
            slug: (element.widget as TvStationTile).station.slug as String,
            top: app.tester.getTopLeft(find.byWidget(element.widget)).dy,
          ),
      ];
      final top = tiles.map((t) => t.top).reduce((a, b) => a < b ? a : b);
      final firstLine = {
        for (final t in tiles)
          if ((t.top - top).abs() < 1) t.slug,
      };
      await app.pressRemoteUntil(
          LogicalKeyboardKey.arrowDown, () => app.focusedCardSlug != null,
          reason: 'the focus to reach the cards', presses: 3);
      expect(firstLine, contains(app.focusedCardSlug));
      await app.pressRemote(LogicalKeyboardKey.arrowDown);
      await app.waitFor(
          () =>
              app.focusedCardSlug != null &&
              !firstLine.contains(app.focusedCardSlug),
          reason: 'Down to reach the next line of "Pentru tine"; '
              'first line $firstLine, focus ${app.focusedCardSlug}');
    });
  });

  group('Scrubbing a playlist item', () {
    test(
        'Up from the buttons reaches the progress bar; Left and Right, held '
        'or pressed, and the fast-forward key move through the clip',
        (app) async {
      final pressedAt = await app.pressCard(Stations.audioPlaylist);
      await expectPlays(app, Stations.audioPlaylist, since: pressedAt);
      await app.waitFor(
        () =>
            (playlist().duration.value ?? Duration.zero) > Duration.zero &&
            playlist().position.value > const Duration(seconds: 1),
        reason: 'the clip to play',
      );
      // Up, row by row, to the player's buttons, then once more.
      await app.pressRemoteUntil(LogicalKeyboardKey.arrowUp,
          () => app.focusedIn<TvPlaylistScrubber>() != null,
          reason: 'the focus to reach the progress bar', presses: 12);

      Future<void> expectMoved(Duration from, Duration atLeast,
          {required String reason}) {
        return app.waitFor(
          () => playlist().position.value >= from + atLeast,
          reason: reason,
          timeout: const Duration(seconds: 15),
        );
      }

      var from = playlist().position.value;
      await app.pressRemote(LogicalKeyboardKey.arrowRight);
      await expectMoved(from, const Duration(seconds: 9),
          reason: 'a press on Right to jump 10 s');

      from = playlist().position.value;
      await app.holdRemote(
          LogicalKeyboardKey.arrowRight, const Duration(seconds: 3));
      await expectMoved(from, const Duration(seconds: 45),
          reason: 'Right held for 3 s to run faster than presses');

      from = playlist().position.value;
      await app.pressRemote(LogicalKeyboardKey.mediaFastForward);
      await expectMoved(from, const Duration(seconds: 9),
          reason: 'fast-forward to jump 10 s in the clip');
      expect(app.audio.currentStation.valueOrNull?.slug,
          Stations.audioPlaylist.slug,
          reason: 'fast-forward stays in the clip');

      await app.pressRemote(LogicalKeyboardKey.arrowDown);
      expect(focusedButton(app), isNotNull,
          reason: 'Down from the bar goes back to the buttons');
    });

    test(
        'the progress bar stands between the playlist\'s line and the '
        'buttons; Up reaches the line, which opens the items to play another',
        (app) async {
      bool onLine() =>
          app.focusedLabel?.endsWith('deschide lista de redare') ?? false;
      Rect focusedRect() => FocusManager.instance.primaryFocus!.rect;

      // A playlist already chosen (the one an earlier test played) only
      // opens the player on its card: play starts it.
      final pressedAt = await app.pressCard(Stations.audioPlaylist);
      await app.waitFor(() => focusedButton(app) != null,
          reason: 'the card to bring the focus to the buttons');
      if (!app.audio.isPlaylistMode) {
        await app.pressRemote(LogicalKeyboardKey.select);
      }
      await expectPlays(app, Stations.audioPlaylist, since: pressedAt);
      await app.waitFor(
        () => (playlist().duration.value ?? Duration.zero) > Duration.zero,
        reason: 'the clip to play',
      );

      // One press, one step: buttons, bar, line, and back down.
      await app.pressRemote(LogicalKeyboardKey.arrowUp);
      expect(app.focusedIn<TvPlaylistScrubber>(), isNotNull,
          reason: 'Up from the buttons reaches the progress bar');
      await app.pressRemote(LogicalKeyboardKey.arrowUp);
      expect(onLine(), isTrue,
          reason: 'Up from the bar reaches the playlist\'s line');
      await app.pressRemote(LogicalKeyboardKey.arrowDown);
      expect(app.focusedIn<TvPlaylistScrubber>(), isNotNull,
          reason: 'Down from the line goes back to the bar');
      await app.pressRemote(LogicalKeyboardKey.arrowDown);
      expect(focusedButton(app), isNotNull,
          reason: 'Down from the bar goes back to the buttons');

      // Measured once the tune-in has settled: the player at full size.
      final buttons = focusedRect();
      await app.pressRemote(LogicalKeyboardKey.arrowUp);
      final bar = focusedRect();
      await app.pressRemote(LogicalKeyboardKey.arrowUp);
      final line = app.tester.getRect(find.descendant(
          of: find.byType(TvPlayerPane),
          matching: find.text('Listă de redare · 2 piese')));
      expect(line.bottom, lessThanOrEqualTo(bar.top),
          reason: 'the bar stands under the line, not over it');
      expect(bar.bottom, lessThanOrEqualTo(buttons.top),
          reason: 'the buttons stand under the bar');

      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(
        () =>
            app.focusedLabel?.startsWith('E2E Audio Playlist sermon') ?? false,
        reason: 'the line to open the items, on the one playing',
      );
      await app.pressRemote(LogicalKeyboardKey.arrowDown);
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(
        () =>
            playlist().currentItem.valueOrNull?.id ==
                Stations.audioPlaylist.secondAudioItemId &&
            find.byType(TvSheetPanel).evaluate().isEmpty,
        reason: 'the second item to play and the list to close',
      );
    });

    test('on a radio, fast-forward still changes the station', (app) async {
      final pressedAt = await app.pressCard(Stations.alpha);
      await expectPlays(app, Stations.alpha, since: pressedAt);
      await app.pressRemote(LogicalKeyboardKey.mediaFastForward);
      await app.waitFor(
        () => app.audio.currentStation.valueOrNull?.slug != Stations.alpha.slug,
        reason: 'fast-forward to tune in the next station',
      );
    });
  });

  group('Resting', () {
    bool rests() => find.byType(TvRestingScreen).evaluate().isNotEmpty;

    Future<void> wakeWith(RadioApp app, LogicalKeyboardKey key) async {
      await app.pressRemote(key);
      await app.waitFor(() => !rests(), reason: 'a press to wake the screen');
    }

    test(
        'a tune-in from a card brings the focus to play and rests the '
        'screen a while later; a press only wakes it', (app) async {
      final pressedAt = await app.pressCard(Stations.alpha);
      expect(focusedButton(app), anyOf('Pauză', 'Redă'),
          reason: 'the press on the card brings the focus up to play');
      await expectPlays(app, Stations.alpha, since: pressedAt);

      await app.waitFor(rests,
          reason: 'the screen to rest about 8 s after the tune-in',
          timeout: const Duration(seconds: 15));
      await wakeWith(app, LogicalKeyboardKey.arrowRight);
      expect(focusedButton(app), 'Pauză',
          reason: 'Right only woke the screen, the focus still on pause');
    });

    test(
        'Back while a station plays rests the screen at once; the next '
        'press wakes it, the focus where it was', (app) async {
      final pressedAt = await app.pressCard(Stations.alpha);
      await expectPlays(app, Stations.alpha, since: pressedAt);
      await app.pressRemote(LogicalKeyboardKey.arrowRight);
      expect(focusedButton(app), 'Postul următor', reason: app.describe());

      await app.tester.binding.handlePopRoute();
      await app.waitFor(rests,
          reason: 'Back to rest the screen at once',
          timeout: const Duration(seconds: 2));
      // A press wakes it, and a second one right after does nothing.
      await app.pressRemote(LogicalKeyboardKey.arrowDown);
      await app.pressRemote(LogicalKeyboardKey.arrowRight);
      await app.waitFor(() => !rests(), reason: 'a press to wake the screen');
      expect(focusedButton(app), 'Postul următor',
          reason: 'Down only woke the screen and Right right after it did '
              'nothing: the focus where it was');
      expect(app.audio.currentStation.valueOrNull?.slug, Stations.alpha.slug,
          reason: 'resting changed nothing that plays');
    });

    test(
        'on the resting screen Play/Pause pauses and plays, and next '
        'changes the station, without waking it', (app) async {
      final pressedAt = await app.pressCard(Stations.alpha);
      await expectPlays(app, Stations.alpha, since: pressedAt);
      await app.tester.binding.handlePopRoute();
      await app.waitFor(rests,
          reason: 'Back to rest the screen at once',
          timeout: const Duration(seconds: 2));

      await app.pressRemote(LogicalKeyboardKey.mediaPlayPause);
      await app.waitFor(() => !app.audio.playbackState.value.playing,
          reason: 'Play/Pause to pause under the resting screen');
      await app.pumpFor(const Duration(milliseconds: 1500));
      expect(rests(), isTrue, reason: 'pausing did not wake the screen');

      final playAt = DateTime.now();
      await app.pressRemote(LogicalKeyboardKey.mediaPlayPause);
      await expectPlays(app, Stations.alpha, since: playAt);
      expect(rests(), isTrue, reason: 'playing did not wake the screen');

      await app.pressRemote(LogicalKeyboardKey.mediaTrackNext);
      await app.waitFor(
        () => app.audio.currentStation.valueOrNull?.slug != Stations.alpha.slug,
        reason: 'next to tune in the station after',
      );
      await app.pumpFor(const Duration(milliseconds: 1500));
      expect(rests(), isTrue, reason: 'next did not wake the screen');
    });
  });

  group('Pentru tine', () {
    // A new install has no favorites: the first row is "Pentru tine", every
    // station in the phone's order of that name, and the station after
    // one pressed there is the next card of the row.
    test(
        '"Pentru tine" is the first row, in the phone\'s order; the next '
        'station is the next card', (app) async {
      final order = [
        for (final s in app.audio.stationDataService.orderedStations.value)
          s.slug,
      ];
      expect(order, isNotEmpty);
      expect(find.text('Pentru tine'), findsOneWidget);

      await app.pressRemoteUntil(
          LogicalKeyboardKey.arrowDown, () => app.focusedCardSlug != null,
          reason: 'the focus to reach the rows', presses: 3);
      final shown = [app.focusedCardSlug];
      for (var n = 1; n < 4; n++) {
        await app.pressRemote(LogicalKeyboardKey.arrowRight);
        shown.add(app.focusedCardSlug);
      }
      expect(shown, order.take(4).toList(), reason: app.describe());

      // The fourth card's station, then "Postul următor": the fifth.
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(
          () => app.audio.currentStation.valueOrNull?.slug == order[3],
          reason: 'the pressed card to play');
      await app.pressRemoteUntil(LogicalKeyboardKey.arrowRight,
          () => focusedButton(app) == 'Postul următor',
          reason: 'the next station button', presses: 3);
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(
          () => app.audio.currentStation.valueOrNull?.slug == order[4],
          reason: 'next to play the row\'s next card, ${order[4]}');
    });
  });

  group('Continue watching', () {
    // The entry's link, opened as the TV's home screen does: an Android
    // VIEW intent the app receives as a new intent.
    test('its link resumes the item where the listener stopped', (app) async {
      const station = Stations.audioPlaylist;
      final link = Uri.parse('radiocrestin://${station.slug}'
          '?item=${station.audioItemId}&t=125');
      final opened =
          await launchUrl(link, mode: LaunchMode.externalApplication);
      expect(opened, isTrue, reason: 'the link to open the app');
      // Between 2:05 and 2:20: for a moment after the tune-in the position
      // can still be the radio played before (sampled every 250 ms), far
      // past it; a resume from anywhere else never gets there.
      const resumed = Duration(seconds: 125);
      const notFurther = Duration(seconds: 140);
      await app.waitFor(
        () {
          final position = playlist().position.value;
          return app.audio.currentStation.valueOrNull?.slug == station.slug &&
              playlist().currentItem.valueOrNull?.id == station.audioItemId &&
              app.audio.playbackState.value.playing &&
              position >= resumed &&
              position < notFurther;
        },
        reason: 'the item to play from 2:05, not further',
        timeout: const Duration(seconds: 30),
      );
      await app.waitFor(
          () => find.byType(TvRestingScreen).evaluate().isNotEmpty,
          reason: 'the playing screen once it plays, as opened from the '
              "TV's home screen",
          timeout: const Duration(seconds: 5));
    });
  });
}
