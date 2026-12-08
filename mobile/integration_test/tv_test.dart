import 'dart:async';
import 'dart:io';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:integration_test/integration_test.dart';
import 'package:path_provider/path_provider.dart';
import 'package:radio_crestin/services/home_display.dart';
import 'package:radio_crestin/services/playlist_controller.dart';
import 'package:radio_crestin/services/station_data_service.dart';
import 'package:radio_crestin/services/video_playback_service.dart';
import 'package:radio_crestin/services/video_subtitles.dart';
import 'package:radio_crestin/tv/ambient/tv_ambient_settings.dart';
import 'package:radio_crestin/tv/ambient/tv_fireplace.dart';
import 'package:radio_crestin/tv/ambient/tv_fireplace_views.dart';
import 'package:radio_crestin/tv/ambient/tv_background_gallery.dart';
import 'package:radio_crestin/tv/ambient/tv_gallery_picture.dart';
import 'package:radio_crestin/tv/ambient/tv_resting_lyrics.dart';
import 'package:radio_crestin/tv/ambient/tv_resting_screens.dart';
import 'package:radio_crestin/tv/ambient/tv_video_quality.dart';
import 'package:radio_crestin/tv/home/tv_now_playing_item.dart';
import 'package:radio_crestin/tv/home/tv_station_tile.dart';
import 'package:radio_crestin/tv/player/tv_player_pane.dart';
import 'package:radio_crestin/tv/pages/tv_settings.dart';
import 'package:radio_crestin/tv/player/tv_next_station_button.dart';
import 'package:radio_crestin/tv/player/tv_playlist_scrubber.dart';
import 'package:radio_crestin/tv/tv_playback_steps.dart';
import 'package:radio_crestin/tv/widgets/tv_brand_mark.dart';
import 'package:radio_crestin/tv/widgets/tv_circle_button.dart';
import 'package:radio_crestin/tv/widgets/tv_corner_button.dart';
import 'package:radio_crestin/tv/widgets/tv_marquee_text.dart';
import 'package:radio_crestin/tv/widgets/tv_sheet.dart';
import 'package:radio_crestin/tv/widgets/tv_video_surface.dart';
import 'package:radio_crestin/tv/widgets/tv_youtube_search_sheet.dart';
import 'package:url_launcher/url_launcher.dart';

import 'harness/fake_radio_server.dart';
import 'harness/network_conditions.dart';
import 'harness/quick_presses.dart';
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

  /// How much of [element] shows, 0 to 1: its fades' opacities multiplied.
  double shownPart(Element element) {
    var part = 1.0;
    element.visitAncestorElements((ancestor) {
      switch (ancestor.widget) {
        case Opacity(:final opacity):
          part *= opacity;
        case FadeTransition(:final opacity):
          part *= opacity.value;
      }
      return part > 0;
    });
    return part;
  }

  /// The list's "Se aude acum" item, of [station], holds the focus.
  bool onNowPlaying(RadioApp app, FakeStation station) {
    final label = app.focusedLabel ?? '';
    return label.startsWith('Se aude acum: ') &&
        label.endsWith(', pe ${station.title}');
  }

  bool rests() => find.byType(TvRestingScreen).evaluate().isNotEmpty;

  /// From the station page's buttons, Up to the corner and its "Ascunde
  /// butoanele": the resting screen at once.
  Future<void> restNow(RadioApp app) async {
    await app.pressRemote(LogicalKeyboardKey.arrowUp);
    await app.pressRemoteUntil(LogicalKeyboardKey.arrowRight,
        () => focusedButton(app) == 'Ascunde butoanele',
        reason: 'the focus to reach "Ascunde butoanele"');
    await app.pressRemote(LogicalKeyboardKey.select);
    await app.waitFor(rests,
        reason: 'the playing screen at once',
        timeout: const Duration(seconds: 3));
  }

  group('Lyrics', () {
    test(
        'the lyrics button turns the song\'s words on the playing screen '
        'off and on, as "Versuri pe ecranul de redare" in Settings',
        (app) async {
      final settings = TvAmbientSettings.instance;
      addTearDown(() => settings.setShowsRestingLyrics(true));
      final notice = find.descendant(
          of: find.byType(TvRestingScreen),
          matching: find.text('Melodia are versuri'));
      bool wordsShow() => app.tester
          .widgetList<TvRestingLyricLine>(find.descendant(
              of: find.byType(TvRestingScreen),
              matching: find.byType(TvRestingLyricLine)))
          .any((line) => line.alpha > 0);

      final pressedAt = await app.pressCard(Stations.beta);
      await expectPlays(app, Stations.beta, since: pressedAt);
      // On the page, play in focus; the lyrics come after the like and the
      // dislike, named for what a press does: the words show by default.
      await app.pressRemoteUntil(LogicalKeyboardKey.arrowRight,
          () => focusedButton(app) == 'Ascunde versurile',
          reason: 'the focus to reach the lyrics button, on');

      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(() => focusedButton(app) == 'Arată versurile',
          reason: 'a press turns it off, the focus stays on it');
      expect(settings.showsRestingLyrics, isFalse,
          reason: 'the same value as Settings\' row');
      expect(find.byType(TvSheetPanel), findsNothing,
          reason: 'no page or sheet opens');
      expect(app.audio.playbackState.value.playing, isTrue,
          reason: app.describe());
      await restNow(app);
      await app.waitFor(() => notice.evaluate().isNotEmpty,
          reason: 'off, the playing screen says the song has lyrics');
      expect(wordsShow(), isFalse, reason: 'and shows no words');

      await app.pressRemote(LogicalKeyboardKey.arrowLeft);
      await app.waitFor(() => !rests(), reason: 'a press to wake the screen');
      // It wakes on play; the presses of the half second after only end
      // the wake.
      await app.pumpFor(const Duration(milliseconds: 700));
      await app.pressRemoteUntil(LogicalKeyboardKey.arrowRight,
          () => focusedButton(app) == 'Arată versurile',
          reason: 'the focus back on the lyrics button, off');
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(() => focusedButton(app) == 'Ascunde versurile',
          reason: 'a second press turns it on again');
      expect(settings.showsRestingLyrics, isTrue);
      await restNow(app);
      await app.waitFor(wordsShow,
          reason: 'on, the playing screen shows the song\'s words');
      expect(notice, findsNothing, reason: 'the words show: no notice');
    });

    test('a song without lyrics has no lyrics button in reach', (app) async {
      final pressedAt = await app.pressCard(Stations.alpha);
      await expectPlays(app, Stations.alpha, since: pressedAt);
      await app.pressRemoteUntil(LogicalKeyboardKey.arrowRight,
          () => focusedButton(app) == 'Nu îmi place',
          reason: 'the focus to reach the dislike button');
      await app.pressRemote(LogicalKeyboardKey.arrowRight);
      expect(focusedButton(app), 'Nu îmi place',
          reason: 'the empty lyrics place takes no focus, and Right past '
              'the last button goes nowhere');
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
        'a third row\'s card opens its station page, with no rows; Back '
        'goes back to that card, the list scrolled as it was', (app) async {
      await app.pressRemoteUntil(
          LogicalKeyboardKey.arrowDown, () => app.focusedCardSlug != null,
          reason: 'the focus to reach the rows', presses: 3);
      await app.pressRemote(LogicalKeyboardKey.arrowDown);
      await app.pressRemote(LogicalKeyboardKey.arrowDown);
      await app.pressRemote(LogicalKeyboardKey.arrowRight);
      final slug = app.focusedCardSlug;
      expect(slug, isNotNull, reason: 'a card of the third row in focus');
      await app.pumpFor(const Duration(milliseconds: 500));
      final card = FocusManager.instance.primaryFocus!;
      final cardTop = card.rect.top;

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
      await app.waitFor(() => focusedButton(app) != null,
          reason: 'the station page to open, play in focus');
      expect(focusedButton(app), anyOf('Pauză', 'Redă'));
      await app.pressRemote(LogicalKeyboardKey.arrowDown);
      expect(app.focusedCardSlug, isNull,
          reason: 'the page has no rows: Down reaches no card');

      await app.tester.binding.handlePopRoute();
      await app.waitFor(() => FocusManager.instance.primaryFocus == card,
          reason: 'Back to go back to the card the page was opened from');
      await app.pumpFor(const Duration(milliseconds: 500));
      expect(card.rect.top, closeTo(cardTop, 2),
          reason: 'the list scrolled as it was');
    });

    test(
        'Up from the first row reaches "Se aude acum" over the rows, which '
        'opens the page of what plays; Back comes back to it', (app) async {
      final pressedAt = await app.pressCard(Stations.alpha);
      await expectPlays(app, Stations.alpha, since: pressedAt);
      await app.tester.binding.handlePopRoute();
      await app.waitFor(() => app.focusedCardSlug == Stations.alpha.slug,
          reason: 'Back to go back to the list');
      await app.pressRemoteUntil(
          LogicalKeyboardKey.arrowUp, () => onNowPlaying(app, Stations.alpha),
          reason: 'Up from the rows to reach what plays, over them',
          presses: 12);
      final previous = app.focusedLabel;
      await app.pressRemote(LogicalKeyboardKey.arrowUp);
      expect(focusedButton(app), 'Setări',
          reason: 'Up from what plays reaches Settings; it was $previous');
      await app.pressRemote(LogicalKeyboardKey.arrowDown);
      expect(onNowPlaying(app, Stations.alpha), isTrue,
          reason: 'Down from Settings comes back to what plays');
      await app.pressRemote(LogicalKeyboardKey.arrowUp);
      await app.pressRemote(LogicalKeyboardKey.arrowLeft);
      expect(focusedButton(app), 'Pornește șemineul',
          reason: 'the list\'s corner has the fireplace\'s button, shown by '
              'default, and Settings: the sleep timer is on the station '
              'page only');
      await app.pressRemote(LogicalKeyboardKey.arrowLeft);
      expect(focusedButton(app), 'Pornește șemineul',
          reason: 'nothing left of it');
      await app.pressRemote(LogicalKeyboardKey.arrowRight);
      expect(focusedButton(app), 'Setări');
      await app.pressRemote(LogicalKeyboardKey.arrowDown);

      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(() => focusedButton(app) == 'Pauză',
          reason: '"Se aude acum" to open the page, play in focus');
      await app.tester.binding.handlePopRoute();
      await app.waitFor(() => onNowPlaying(app, Stations.alpha),
          reason: 'Back to come back to "Se aude acum"');
      await app.pressRemote(LogicalKeyboardKey.arrowDown);
      expect(app.focusedCardSlug, isNotNull,
          reason: 'Down from "Se aude acum" reaches the first row');
      await app.pressRemote(LogicalKeyboardKey.arrowUp);
      expect(onNowPlaying(app, Stations.alpha), isTrue,
          reason: 'Up from the first row comes back to it');
    });

    test(
        '"Toate posturile", its name alone first among the top right '
        'buttons, the brand top left: Up from the page lands on it, and it '
        'goes back to the card that opened the page, or to "Se aude acum"',
        (app) async {
      final pressedAt = await app.pressCard(Stations.alpha);
      await expectPlays(app, Stations.alpha, since: pressedAt);
      await app.pressRemote(LogicalKeyboardKey.arrowUp);
      expect(app.focusedLabel, 'Toate posturile',
          reason: 'Up from play lands on it; ${app.describe()}');
      final allStations = FocusManager.instance.primaryFocus!.rect;
      expect(
          find.descendant(
              of: find.byWidgetPredicate(
                  (w) => w is TvCapsuleButton && w.title == 'Toate posturile'),
              matching: find.byType(Icon)),
          findsNothing,
          reason: 'its name alone, no icon');
      final screen = app.tester.getSize(find.byType(TvPlayerPane));
      expect(allStations.left, greaterThan(screen.width / 2),
          reason: 'in the top right group');
      final brand = app.tester.getRect(find.byType(TvBrandMark));
      expect(brand.left, lessThan(screen.width / 4),
          reason: 'the brand stays top left');
      expect(brand.top, lessThan(allStations.bottom));

      await app.pressRemote(LogicalKeyboardKey.arrowRight);
      expect(focusedButton(app), 'Melodii recente',
          reason: 'the corner\'s other buttons come after it');
      expect(FocusManager.instance.primaryFocus!.rect.left,
          greaterThan(allStations.right));
      await app.pressRemote(LogicalKeyboardKey.arrowLeft);
      expect(app.focusedLabel, 'Toate posturile',
          reason: 'Left from the corner\'s first button comes back to it');
      await app.pressRemote(LogicalKeyboardKey.arrowDown);
      expect(focusedButton(app), 'Pauză', reason: 'Down from it reaches play');

      Future<void> pressBackToList() async {
        await app.pressRemote(LogicalKeyboardKey.arrowUp);
        expect(app.focusedLabel, 'Toate posturile', reason: app.describe());
        await app.pressRemote(LogicalKeyboardKey.select);
      }

      await pressBackToList();
      await app.waitFor(() => app.focusedCardSlug == Stations.alpha.slug,
          reason: '"Toate posturile" to close the page, back on its card');
      expect(app.audio.playbackState.value.playing, isTrue,
          reason: 'the station keeps playing');

      await app.pressRemoteUntil(
          LogicalKeyboardKey.arrowUp, () => onNowPlaying(app, Stations.alpha),
          reason: 'Up to reach what plays', presses: 12);
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(() => focusedButton(app) == 'Pauză',
          reason: '"Se aude acum" to open the page, play in focus');
      await pressBackToList();
      await app.waitFor(() => onNowPlaying(app, Stations.alpha),
          reason: '"Toate posturile" to go back to "Se aude acum"');
    });

    test(
        'a YouTube station\'s page offers "Postul următor" over its card, '
        'Up from "Sari peste", "Toate posturile" over it; it tunes that '
        'station in on the same page, play in focus', (app) async {
      await app.pressCard(Stations.youtubePlaylist);
      final nextButton = find.byType(TvNextStationButton);
      await app.waitFor(
          () =>
              find.byType(TvYoutubeUpNextCard).evaluate().isNotEmpty &&
              nextButton.evaluate().isNotEmpty,
          reason: 'the YouTube card to show, "Postul următor" over it',
          timeout: const Duration(seconds: 30));
      final next = app.tester.widget<TvNextStationButton>(nextButton).station;
      await app.waitFor(() => app.focusedLabel == 'Sari peste',
          reason: 'the card\'s "Sari peste" to take the focus');
      await app.pressRemote(LogicalKeyboardKey.arrowUp);
      expect(app.focusedLabel, 'Postul următor: ${next.title}',
          reason: 'Up from the card reaches "Postul următor"');
      await app.pressRemote(LogicalKeyboardKey.arrowUp);
      expect(app.focusedLabel, 'Toate posturile',
          reason: 'Up from it reaches the top line');
      await app.pressRemote(LogicalKeyboardKey.arrowDown);
      expect(app.focusedLabel, 'Postul următor: ${next.title}',
          reason: 'Down from the top line comes back to it');
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(
          () =>
              app.audio.currentStation.valueOrNull?.slug == next.slug &&
              find.byType(TvYoutubeUpNextCard).evaluate().isEmpty &&
              focusedButton(app) != null,
          reason: '${next.title} to take over the page, its buttons in focus',
          timeout: const Duration(seconds: 30));
      await app.pumpFor(const Duration(seconds: 1));
      expect(focusedButton(app), anyOf('Pauză', 'Redă'),
          reason: 'play in focus on the next station\'s page');
    });

    test(
        'a playlist station\'s page opens with play in focus, and keeps it '
        'while its progress bar and its line come', (app) async {
      // A radio plays first: the playlist's page replaces its buttons.
      var pressedAt = await app.pressCard(Stations.alpha);
      await expectPlays(app, Stations.alpha, since: pressedAt);
      pressedAt = await app.pressCard(Stations.audioPlaylist);
      await app.waitFor(
          () =>
              app.focusedIn<TvPlayerPane>() != null &&
              find.byType(TvPlaylistScrubber).evaluate().isNotEmpty,
          reason: 'the playlist\'s page to open, with its progress bar');
      // Past the page's fade and its settling.
      await app.pumpFor(const Duration(seconds: 2));
      expect(focusedButton(app), anyOf('Pauză', 'Redă'),
          reason: 'play in focus on the playlist\'s page; '
              'focus on ${app.focusedLabel}');
      await expectPlays(app, Stations.audioPlaylist, since: pressedAt);
      expect(focusedButton(app), 'Pauză', reason: app.describe());

      // From "Se aude acum" too.
      await app.tester.binding.handlePopRoute();
      await app.pressRemoteUntil(LogicalKeyboardKey.arrowUp,
          () => onNowPlaying(app, Stations.audioPlaylist),
          reason: 'Up to reach what plays', presses: 12);
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.pumpFor(const Duration(seconds: 2));
      expect(focusedButton(app), 'Pauză',
          reason: '"Se aude acum" opens the playlist\'s page on play');
    });

    test(
        'Up from the buttons lands on "Toate posturile", Right from there '
        'walks the corner; Right past the last button goes nowhere; Down '
        'from the corner comes back to play', (app) async {
      final pressedAt = await app.pressCard(Stations.alpha);
      await expectPlays(app, Stations.alpha, since: pressedAt);
      await app.pressRemote(LogicalKeyboardKey.arrowRight);
      expect(focusedButton(app), 'Postul următor', reason: app.describe());
      // Its name shows under it, and only its own.
      double nameShown(String name) => app.tester
          .widget<AnimatedOpacity>(find
              .ancestor(
                  of: find.text(name), matching: find.byType(AnimatedOpacity))
              .first)
          .opacity;
      expect(nameShown('Postul următor'), 1,
          reason: 'the selected button\'s name shows under it');
      expect(nameShown('Postul anterior'), 0,
          reason: 'the other buttons\' names stay hidden');

      await app.pressRemote(LogicalKeyboardKey.arrowUp);
      expect(app.focusedLabel, 'Toate posturile',
          reason: 'Up from the buttons lands on "Toate posturile"');
      await app.pressRemote(LogicalKeyboardKey.arrowDown);
      expect(focusedButton(app), anyOf('Pauză', 'Redă'),
          reason: 'Down from it comes back to play');

      for (var n = 0; n < 8; n++) {
        await app.pressRemote(LogicalKeyboardKey.arrowRight);
      }
      expect(focusedButton(app), 'Nu îmi place',
          reason: 'Right past the last button goes nowhere');
      await app.pressRemote(LogicalKeyboardKey.arrowUp);
      await app.pressRemote(LogicalKeyboardKey.arrowRight);
      expect(focusedButton(app), 'Melodii recente', reason: app.describe());
      await app.pressRemote(LogicalKeyboardKey.arrowRight);
      expect(focusedButton(app), 'Adaugă la favorite', reason: app.describe());

      await app.pressRemote(LogicalKeyboardKey.arrowDown);
      expect(focusedButton(app), anyOf('Pauză', 'Redă'),
          reason: 'Down from the corner comes back to play');
    });
  });

  group('Se aude acum', () {
    test(
        'it is the list\'s first item: down the rows it scrolls up and away, '
        'fading, and comes back at the top', (app) async {
      final pressedAt = await app.pressCard(Stations.alpha);
      await expectPlays(app, Stations.alpha, since: pressedAt);
      await app.tester.binding.handlePopRoute();
      await app.pressRemoteUntil(
          LogicalKeyboardKey.arrowUp, () => onNowPlaying(app, Stations.alpha),
          reason: 'Up to reach what plays', presses: 12);
      final item = find.ancestor(
          of: find.byType(TvNowPlayingItem, skipOffstage: false),
          matching: find.byType(Opacity, skipOffstage: false));
      double shown() => app.tester.widget<Opacity>(item.first).opacity;
      Rect at() => app.tester.getRect(item.first);
      final top = at().top;
      expect(shown(), 1, reason: 'clear at the top');

      await app.pressRemote(LogicalKeyboardKey.arrowDown);
      await app.pumpFor(const Duration(milliseconds: 600));
      expect(at().top, closeTo(top, 1),
          reason: 'the first row keeps it in sight');
      expect(shown(), 1);

      await app.pressRemote(LogicalKeyboardKey.arrowDown);
      await app.pumpFor(const Duration(milliseconds: 600));
      expect(at().bottom, lessThan(top),
          reason: 'it went up with the rows, as their first item');
      expect(shown(), 0, reason: 'faded out past the brand\'s line');

      await app.pressRemote(LogicalKeyboardKey.arrowUp);
      await app.pumpFor(const Duration(milliseconds: 600));
      expect(at().top, closeTo(top, 1), reason: 'back at the top with it');
      expect(shown(), 1);
    });

    test(
        'a press on it starts its station again when it no longer plays, and '
        'opens its page on pause; while it plays, a press only opens the '
        'page', (app) async {
      final pressedAt = await app.pressCard(Stations.alpha);
      await expectPlays(app, Stations.alpha, since: pressedAt);
      await app.waitFor(() => focusedButton(app) == 'Pauză',
          reason: 'its page, play in focus');
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(
          () =>
              !app.audio.playbackState.value.playing &&
              focusedButton(app) == 'Redă',
          reason: 'the station to pause');
      await app.tester.binding.handlePopRoute();
      await app.pressRemoteUntil(
          LogicalKeyboardKey.arrowUp, () => onNowPlaying(app, Stations.alpha),
          reason: 'Up to reach what plays', presses: 12);

      final again = DateTime.now();
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(() => focusedButton(app) == 'Pauză',
          reason: 'its page to open on pause, the station starting');
      await expectPlays(app, Stations.alpha, since: again);

      // Playing: the page alone, the stream left as it is.
      await app.tester.binding.handlePopRoute();
      await app.waitFor(() => onNowPlaying(app, Stations.alpha),
          reason: 'Back to come back to "Se aude acum"');
      var stopped = false;
      final watch = app.audio.playbackState.stream
          .listen((state) => stopped |= !state.playing);
      addTearDown(watch.cancel);
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(() => focusedButton(app) == 'Pauză',
          reason: 'its page to open, play in focus');
      await app.pumpFor(const Duration(seconds: 1));
      expect(app.audio.currentStation.valueOrNull?.slug, Stations.alpha.slug);
      expect(stopped, isFalse,
          reason: 'what plays plays on, not tuned in again');
    });
  });

  group('Station page', () {
    test(
        'previous and next show the other station on the press\'s own '
        'frame, quick presses walking on one by one; the lines and the '
        'buttons keep their places, whatever the station', (app) async {
      final pressedAt = await app.pressCard(Stations.alpha);
      await expectPlays(app, Stations.alpha, since: pressedAt);
      await app.pumpFor(const Duration(seconds: 1));
      final pane = find.byType(TvPlayerPane);
      Finder inPane(Finder finder) =>
          find.descendant(of: pane, matching: finder);
      Finder stationLine(String title) =>
          inPane(find.text(title.toUpperCase()));
      final title = inPane(find.byType(TvMarqueeText)).first;
      final play = inPane(find.byWidgetPredicate((w) =>
          w is TvCircleButton && (w.label == 'Pauză' || w.label == 'Redă')));
      final lineAt = app.tester.getRect(stationLine(Stations.alpha.title));
      final titleAt = app.tester.getRect(title);
      final playAt = app.tester.getRect(play);

      await app.pressRemote(LogicalKeyboardKey.arrowRight);
      expect(focusedButton(app), 'Postul următor', reason: app.describe());
      final data = GetIt.instance<StationDataService>();
      String shown = Stations.alpha.slug;
      String? shownTitle;
      for (var n = 0; n < 3; n++) {
        final next = data.getNextStation(shown)!;
        shown = next.slug;
        shownTitle = next.title;
        await app.tester
            .sendKeyEvent(LogicalKeyboardKey.select, platform: 'android');
        await app.tester.pump();
        expect(stationLine(next.title), findsOneWidget,
            reason: 'press ${n + 1} shows ${next.title} on its own frame; '
                '${app.describe()}');
      }
      await app.waitFor(
          () =>
              app.audio.currentStation.valueOrNull?.slug == shown &&
              app.audio.playbackState.value.playing,
          reason: 'the last station picked, $shownTitle, to play',
          timeout: const Duration(seconds: 30));
      await app.pumpFor(const Duration(seconds: 1));
      expect(stationLine(shownTitle!), findsOneWidget, reason: app.describe());
      expect(
          app.tester.getRect(stationLine(shownTitle)).topLeft, lineAt.topLeft,
          reason: 'the station\'s line in its place');
      expect(app.tester.getRect(title).topLeft, titleAt.topLeft,
          reason: 'the song in its place');

      // A playlist: its progress bar's room was kept for every station.
      await app.pressCard(Stations.audioPlaylist);
      await app.waitFor(
          () => find.byType(TvPlaylistScrubber).evaluate().isNotEmpty,
          reason: 'the playlist\'s page, with its progress bar');
      await app.pumpFor(const Duration(seconds: 2));
      expect(
          app.tester.getRect(stationLine(Stations.audioPlaylist.title)).topLeft,
          lineAt.topLeft,
          reason: 'a playlist\'s line where a radio\'s is');
      expect(app.tester.getRect(title).topLeft, titleAt.topLeft,
          reason: 'its item where a radio\'s song is');
      expect(app.tester.getRect(play).topLeft, playAt.topLeft,
          reason: 'its buttons where a radio\'s are');
    });

    test(
        'a station that names no song shows its name on the song\'s line, '
        'the artist\'s line empty in its place, on its page, its card, '
        '"Se aude acum" and the resting screen', (app) async {
      var pressedAt = await app.pressCard(Stations.alpha);
      await expectPlays(app, Stations.alpha, since: pressedAt);
      await app.pumpFor(const Duration(seconds: 1));
      final pane = find.byType(TvPlayerPane);
      Finder inPane(Finder finder) =>
          find.descendant(of: pane, matching: finder);
      Finder marquee(String text) => inPane(
          find.byWidgetPredicate((w) => w is TvMarqueeText && w.text == text));
      final play = inPane(find.byWidgetPredicate((w) =>
          w is TvCircleButton && (w.label == 'Pauză' || w.label == 'Redă')));
      final songAt =
          app.tester.getRect(marquee(Stations.alpha.songTitle)).topLeft;
      final playAt = app.tester.getRect(play).topLeft;

      pressedAt = await app.pressCard(Stations.noSong);
      await expectPlays(app, Stations.noSong, since: pressedAt);
      await app.pumpFor(const Duration(seconds: 1));
      const name = 'E2E No Song';
      expect(marquee(name), findsOneWidget,
          reason: 'its name on the song\'s line; ${app.describe()}');
      expect(inPane(find.text(name.toUpperCase())), findsOneWidget,
          reason: 'and on the station\'s line, where it always is');
      expect(app.tester.getRect(marquee(name)).topLeft, songAt,
          reason: 'where a song stands');
      expect(app.tester.getRect(play).topLeft, playAt,
          reason: 'the buttons where they are under a song and its artist');

      await app.tester.binding.handlePopRoute();
      await app.waitFor(() => app.focusedCardSlug == Stations.noSong.slug,
          reason: 'Back to its card');
      expect(app.focusedLabel, '$name, $name',
          reason: 'its card\'s song line names the station');
      await app.pressRemoteUntil(
          LogicalKeyboardKey.arrowUp, () => onNowPlaying(app, Stations.noSong),
          reason: 'Up to reach what plays', presses: 12);
      expect(app.focusedLabel, 'Se aude acum: $name, pe $name');

      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(() => focusedButton(app) == 'Pauză',
          reason: 'its page, play in focus');
      await app.pressRemote(LogicalKeyboardKey.arrowUp);
      await app.pressRemoteUntil(LogicalKeyboardKey.arrowRight,
          () => focusedButton(app) == 'Ascunde butoanele',
          reason: 'the focus to reach "Ascunde butoanele"');
      await app.pressRemote(LogicalKeyboardKey.select);
      final resting = find.byType(TvRestingScreen);
      await app.waitFor(() => resting.evaluate().isNotEmpty,
          reason: 'the playing screen');
      expect(
          find.descendant(
              of: resting,
              matching: find.byWidgetPredicate(
                  (w) => w is TvMarqueeText && w.text == name)),
          findsOneWidget,
          reason: 'the playing screen\'s song line names the station');
      expect(
          find.descendant(of: resting, matching: find.text(name.toUpperCase())),
          findsOneWidget,
          reason: 'its station line too, where it always is');
    });
  });

  group('Subtitles', () {
    /// The subtitle lines drawn over the video.
    String shownSubtitles(RadioApp app) => [
          for (final e in find
              .descendant(
                  of: find.byType(TvVideoSurface), matching: find.byType(Text))
              .evaluate())
            (e.widget as Text).data ?? '',
        ].join().trim();

    VideoPlaybackService video(RadioApp app) => app.audio.videoService;

    test(
        'a video with subtitles has "Subtitrări" after its buttons; a '
        'language chosen shows its lines over the video, "Dezactivate" '
        'hides them (needs the internet: Apple\'s bipbop sample)',
        (app) async {
      await app.pressCard(Stations.subtitlesVideo);
      await app.waitFor(() => video(app).subtitleTracks.isNotEmpty,
          reason: 'the video\'s subtitles to come',
          timeout: const Duration(seconds: 60));
      await app.pressRemoteUntil(LogicalKeyboardKey.arrowRight,
          () => focusedButton(app) == 'Subtitrări',
          reason: 'the focus to reach "Subtitrări"', presses: 10);
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(() => app.focusedLabel == 'Dezactivate',
          reason: 'the choice to open on "Dezactivate"');
      await app.pressRemoteUntil(
          LogicalKeyboardKey.arrowDown, () => app.focusedLabel == 'Engleză',
          reason: 'the languages to offer English', presses: 4);
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(
          () => VideoSubtitles.isShown(video(app).selectedSubtitle),
          reason: 'English subtitles to be chosen');
      await app.waitFor(() => shownSubtitles(app).isNotEmpty,
          reason: 'their lines to show over the video',
          timeout: const Duration(seconds: 45));
      final lines = shownSubtitles(app).split('\n');
      expect(lines.toSet().length, lines.length,
          reason: 'each line once: $lines');

      // Back on the page (it may have rested into the video), then off.
      await app.pressRemoteUntil(LogicalKeyboardKey.arrowRight,
          () => focusedButton(app) == 'Subtitrări',
          reason: 'the focus back on "Subtitrări"', presses: 10);
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(() => app.focusedLabel == 'Dezactivate',
          reason: 'the choice to open again');
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(
          () =>
              !VideoSubtitles.isShown(video(app).selectedSubtitle) &&
              shownSubtitles(app).isEmpty,
          reason: '"Dezactivate" to hide the subtitles');
    });
  });

  group('Settings', () {
    /// From the station page's buttons up to its corner, then Right to
    /// [name].
    Future<void> reachCorner(RadioApp app, String name) async {
      final pressedAt = await app.pressCard(Stations.alpha);
      await expectPlays(app, Stations.alpha, since: pressedAt);
      await app.pressRemote(LogicalKeyboardKey.arrowUp);
      await app.pressRemoteUntil(LogicalKeyboardKey.arrowRight,
          () => focusedButton(app)?.startsWith(name) ?? false,
          reason: 'the focus to reach $name', presses: 12);
    }

    /// Settings opens the settings at once, with no menu first.
    Future<void> openSettingsPage(RadioApp app) async {
      await reachCorner(app, 'Setări');
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(() => find.byType(TvSettings).evaluate().isNotEmpty,
          reason: 'Settings to open');
    }

    test(
        '"Somn", beside Settings, lists the sleep delays; one set names when '
        'it ends and checks it in the list; "Oprit" turns it off',
        (app) async {
      await reachCorner(app, 'Somn');
      await app.pressRemote(LogicalKeyboardKey.arrowRight);
      expect(focusedButton(app), 'Setări',
          reason: 'Settings comes after "Somn"');
      await app.pressRemote(LogicalKeyboardKey.arrowLeft);
      expect(focusedButton(app), 'Somn');

      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(() => app.focusedLabel == 'Oprit',
          reason: 'the delays to open at once, on "Oprit"');
      expect(find.text('Toate setările'), findsNothing);
      await app.pressRemoteUntil(
          LogicalKeyboardKey.arrowDown, () => app.focusedLabel == '15 min',
          reason: 'the delays to offer 15 min', presses: 3);
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(
          () => focusedButton(app)?.startsWith('Somn · până la ') ?? false,
          reason: 'the delay to close the list, its button naming when '
              'the timer ends');
      expect(TvNightModes.instance.sleepMinutes, 15);

      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(() => app.focusedLabel == 'Oprit',
          reason: 'the delays to open again');
      // The newest list: the first may still be fading out under it.
      final setRow = find
          .ancestor(of: find.text('15 min').last, matching: find.byType(Row))
          .first;
      expect(
          find.descendant(
              of: setRow, matching: find.byIcon(Icons.check_rounded)),
          findsOneWidget,
          reason: 'the delay set is checked');
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(() => focusedButton(app) == 'Somn',
          reason: '"Oprit" to turn the timer off');
      expect(TvNightModes.instance.sleepTimerRuns, isFalse);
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
      await app.waitFor(() => find.byType(TvSettings).evaluate().isNotEmpty,
          reason: 'Settings to open at once');
    }

    /// From Settings' rows: "Posturi afișate" set to [mode], then its
    /// station list opened, on its first station.
    Future<void> chooseAndOpenList(RadioApp app, String mode) async {
      await app.pressRemoteUntil(LogicalKeyboardKey.arrowDown,
          () => app.focusedLabel == 'Posturi afișate, Toate',
          reason: 'the focus to reach "Posturi afișate"', presses: 4);
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(() => app.focusedLabel == 'Ce posturi se văd, Toate',
          reason: 'the section to open on its first row');
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(() => app.focusedLabel == 'Toate',
          reason: 'the choices to open on the chosen one');
      await app.pressRemoteUntil(
          LogicalKeyboardKey.arrowDown, () => app.focusedLabel == mode,
          reason: 'the choices to offer "$mode"', presses: 3);
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(() => app.focusedLabel == 'Ce posturi se văd, $mode',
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
      await app.waitFor(() => app.focusedLabel == '${station.title}, $marked',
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
      final beta =
          data.stations.value.firstWhere((s) => s.slug == Stations.beta.slug);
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
      expect(
          find.text('Niciun post ales, așa că se văd toate.'), findsOneWidget,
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
          () =>
              app.audio.currentStation.valueOrNull?.slug == Stations.gamma.slug,
          reason: 'next to play the only other station shown, Gamma');
    });

    /// Presses the row whose label starts with [row], then [choice] among
    /// its choices, which close back onto the row.
    Future<void> choose(RadioApp app, String row, String choice) async {
      await app.pressRemoteUntil(LogicalKeyboardKey.arrowDown,
          () => app.focusedLabel?.startsWith('$row, ') ?? false,
          reason: 'the focus to reach "$row"', presses: 6);
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(
          () =>
              app.focusedLabel != null &&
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
      await app.waitFor(() => app.focusedLabel == 'Ce categorii se văd, Toate',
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
      // Settings was opened from the station page, which has no cards:
      // Back to the list, Up to its header, then Down onto the first line.
      await app.tester.binding.handlePopRoute();
      await app.pressRemoteUntil(LogicalKeyboardKey.arrowUp,
          () => app.focusedLabel?.startsWith('Se aude acum') ?? false,
          reason: 'Back and Up to reach what plays, over the rows',
          presses: 4);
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
    test(
        'a tune-in from a card brings the focus to play and rests the '
        'screen after "Pornește după", a minute at most, not seconds; a '
        'press wakes it on play', (app) async {
      // 30 s, the shortest choice: under the minute, so it counts.
      TvAmbientSettings.instance.setScreensaverDelay(30);
      addTearDown(() => TvAmbientSettings.instance.setScreensaverDelay(300));
      final pressedAt = await app.pressCard(Stations.alpha);
      expect(focusedButton(app), anyOf('Pauză', 'Redă'),
          reason: 'the press on the card brings the focus up to play');
      await expectPlays(app, Stations.alpha, since: pressedAt);

      await app.pumpFor(const Duration(seconds: 12));
      expect(rests(), isFalse,
          reason: 'no rest seconds after the tune-in (it was 8 s)');
      await app.waitFor(rests,
          reason: 'the screen to rest 30 s after the tune-in',
          timeout: const Duration(seconds: 25));
      expect(DateTime.now().difference(pressedAt),
          greaterThan(const Duration(seconds: 28)));
      await app.pressRemote(LogicalKeyboardKey.arrowLeft);
      await app.waitFor(() => !rests(), reason: 'a press to wake the screen');
      expect(focusedButton(app), 'Pauză',
          reason: 'Left only woke the screen, on play');
    });

    test(
        'over a resting video the next channel is named for 5 s; a radio\'s '
        'resting screen names it all the time, a golden step over the edge',
        (app) async {
      Finder flashing(String station) => find.descendant(
          of: find.byType(TvNowPlayingFlash),
          matching: find.text(station.toUpperCase()));
      bool playsVideoOf(FakeStation station) =>
          app.audio.currentStation.valueOrNull?.slug == station.slug &&
          app.audio.isVideoMode.value;

      await app.pressCard(Stations.tvOne);
      await app.waitFor(() => playsVideoOf(Stations.tvOne),
          reason: 'the TV channel to play as a video');
      // A while after the tune-in the screen rests, on the video alone.
      await app.waitFor(
          () => FocusManager.instance.primaryFocus?.debugLabel == 'idle-wake',
          reason: 'the screen to rest on the video alone; the focus on '
              '${FocusManager.instance.primaryFocus}',
          timeout: const Duration(seconds: 20));
      expect(rests(), isFalse, reason: 'a video rests into itself alone');
      expect(flashing(Stations.tvOne.title), findsNothing,
          reason: 'resting names nothing: only a change does');

      // Next, as the phone's next: the channel keys wake the screen.
      await app.pressRemote(LogicalKeyboardKey.mediaTrackNext);
      await app.waitFor(
          () => flashing(Stations.tvTwo.title).evaluate().isNotEmpty,
          reason: 'the next channel to be named over the video');
      final namedAt = DateTime.now();
      await app.waitFor(() => playsVideoOf(Stations.tvTwo),
          reason: 'the next channel to play as a video');
      await app.waitFor(() => flashing(Stations.tvTwo.title).evaluate().isEmpty,
          reason: 'the name to fade away after 5 s',
          timeout: const Duration(seconds: 15));
      expect(DateTime.now().difference(namedAt),
          greaterThan(const Duration(seconds: 4)),
          reason: 'the name stays about 5 s');

      // Back past the first channel to the radio before it.
      await app.pressRemote(LogicalKeyboardKey.mediaTrackPrevious);
      await app.waitFor(() => playsVideoOf(Stations.tvOne),
          reason: 'the channel before to play');
      await app.pressRemote(LogicalKeyboardKey.mediaTrackPrevious);
      final radio = Stations.lastFiller;
      await app.waitFor(
          () =>
              rests() &&
              find
                  .descendant(
                      of: find.byType(TvRestingScreen),
                      matching: find.text(radio.title.toUpperCase()))
                  .evaluate()
                  .isNotEmpty,
          reason: 'a radio after the video to rest into its playing screen, '
              'its name and song on it',
          timeout: const Duration(seconds: 15));
      await app.pumpFor(const Duration(seconds: 6));
      final line = find.descendant(
          of: find.byType(TvRestingScreen),
          matching: find.text(radio.title.toUpperCase()));
      expect(line, findsOneWidget, reason: 'the radio\'s name stays');
      final screen = app.tester.getSize(find.byType(TvRestingScreen));
      final artworkBottom = app.tester
          .getRect(find.descendant(
              of: find.byType(TvRestingScreen),
              matching: find.byType(TvMarqueeText)))
          .bottom;
      expect(artworkBottom,
          lessThanOrEqualTo(screen.height - TvRestingLayout.bottomInset + 1),
          reason: 'the song stands the golden step over the edge');
      expect(artworkBottom,
          greaterThan(screen.height - TvRestingLayout.bottomInset - 60));
    });

    test(
        'any press on the resting screen wakes it on the station page, play '
        'in focus; after Back, Back again goes to the list', (app) async {
      final pressedAt = await app.pressCard(Stations.alpha);
      await expectPlays(app, Stations.alpha, since: pressedAt);
      await app.pressRemote(LogicalKeyboardKey.arrowRight);
      expect(focusedButton(app), 'Postul următor', reason: app.describe());

      // A press wakes it on play, and a second one right after does
      // nothing.
      await restNow(app);
      await app.pressRemote(LogicalKeyboardKey.arrowDown);
      await app.pressRemote(LogicalKeyboardKey.arrowRight);
      await app.waitFor(() => !rests(), reason: 'a press to wake the screen');
      expect(focusedButton(app), 'Pauză',
          reason: 'Down woke the screen on play, wherever the focus was, '
              'and Right right after it did nothing');

      // Back, as the remote sends it: the key (Escape, which the app takes
      // as Back: the test can't send Android's Back key), then the
      // system's Back. The presses of the half second after a wake only
      // end the wake.
      await app.pumpFor(const Duration(milliseconds: 700));
      await restNow(app);
      await app.pressRemote(LogicalKeyboardKey.escape);
      await app.tester.binding.handlePopRoute();
      await app.waitFor(() => !rests() && focusedButton(app) == 'Pauză',
          reason: 'Back to wake the screen on the station page, play in '
              'focus');
      expect(app.audio.currentStation.valueOrNull?.slug, Stations.alpha.slug,
          reason: 'resting changed nothing that plays');
      await app.pumpFor(const Duration(milliseconds: 700));
      await app.tester.binding.handlePopRoute();
      await app.waitFor(() => app.focusedCardSlug == Stations.alpha.slug,
          reason: 'a second Back to go to the list, on the station\'s card');
    });

    test(
        'a song with lyrics rests with its lines above it; with "Versuri pe '
        'ecranul de redare" off, a notice says the song has lyrics',
        (app) async {
      addTearDown(
          () => TvAmbientSettings.instance.setShowsRestingLyrics(true));
      final lines = StationCatalog.lyricLines(Stations.beta);
      Finder onRestingScreen(Finder finder) =>
          find.descendant(of: find.byType(TvRestingScreen), matching: finder);
      // The lines in sight, by their text; which ones depends on how far
      // into the song the listener is.
      List<String> shownLines() => [
            for (final line in app.tester.widgetList<TvRestingLyricLine>(
                onRestingScreen(find.byType(TvRestingLyricLine))))
              if (line.alpha > 0) line.text,
          ];
      final notice = onRestingScreen(find.text('Melodia are versuri'));

      final pressedAt = await app.pressCard(Stations.beta);
      await expectPlays(app, Stations.beta, since: pressedAt);
      await restNow(app);
      // Between two scrolls: the line sung between the one before and the
      // one after (or the first two, waiting), all at one size.
      await app.waitFor(
          () =>
              shownLines().length >= 2 &&
              shownLines().length <= 3 &&
              shownLines().every(lines.contains),
          reason: 'the song\'s lines to show on the resting screen, three '
              'at most: ${shownLines()}');
      final shown = app.tester.widgetList<TvRestingLyricLine>(
          onRestingScreen(find.byType(TvRestingLyricLine)));
      expect({for (final line in shown) line.fontSize}, hasLength(1),
          reason: 'one size for the sung line and the others');
      expect(notice, findsNothing, reason: 'the words show: no notice');
      expect(app.audio.playbackState.value.playing, isTrue,
          reason: 'the station plays on under its lyrics');

      // Off: the words go, a notice over the song says it has some.
      await app.pressRemote(LogicalKeyboardKey.arrowLeft);
      await app.waitFor(() => !rests(), reason: 'a press to wake the screen');
      TvAmbientSettings.instance.setShowsRestingLyrics(false);
      await app.pumpFor(const Duration(milliseconds: 700));
      await restNow(app);
      await app.waitFor(() => notice.evaluate().isNotEmpty,
          reason: 'the notice to say the song has lyrics');
      expect(shownLines(), isEmpty, reason: 'no words while off');

      // A song without lyrics has neither.
      await app.pressRemote(LogicalKeyboardKey.arrowLeft);
      await app.waitFor(() => !rests(), reason: 'a press to wake the screen');
      TvAmbientSettings.instance.setShowsRestingLyrics(true);
      await app.pumpFor(const Duration(milliseconds: 700));
      final alphaAt = await app.pressCard(Stations.alpha);
      await expectPlays(app, Stations.alpha, since: alphaAt);
      await app.pumpFor(const Duration(milliseconds: 700));
      await restNow(app);
      await app.pumpFor(const Duration(seconds: 2));
      expect(shownLines(), isEmpty, reason: 'no lyrics, no words');
      expect(notice, findsNothing, reason: 'no lyrics, no notice');
    });

    test(
        'on the resting screen Play/Pause and the channel keys act and '
        'bring the station\'s page back; next acts without waking it',
        (app) async {
      final pressedAt = await app.pressCard(Stations.alpha);
      await expectPlays(app, Stations.alpha, since: pressedAt);
      await restNow(app);

      await app.pressRemote(LogicalKeyboardKey.mediaPlayPause);
      await app.waitFor(() => !app.audio.playbackState.value.playing,
          reason: 'Play/Pause to pause');
      await app.waitFor(() => !rests() && focusedButton(app) == 'Redă',
          reason: 'pausing to bring the station page back, play in focus');

      await app.pumpFor(const Duration(milliseconds: 700));
      await app.pressRemote(LogicalKeyboardKey.select);
      await expectPlays(app, Stations.alpha, since: DateTime.now());
      await app.pumpFor(const Duration(milliseconds: 700));
      await restNow(app);
      await app.pressRemote(LogicalKeyboardKey.mediaTrackNext);
      await app.waitFor(
        () => app.audio.currentStation.valueOrNull?.slug != Stations.alpha.slug,
        reason: 'next to tune in the station after',
      );
      await app.pumpFor(const Duration(milliseconds: 1500));
      expect(rests(), isTrue, reason: 'next did not wake the screen');

      final before = app.audio.currentStation.valueOrNull?.slug;
      final channelAt = DateTime.now();
      await app.pressRemote(LogicalKeyboardKey.channelUp);
      await app.waitFor(
          () =>
              app.audio.currentStation.valueOrNull?.slug != before &&
              !rests() &&
              focusedButton(app) == 'Pauză',
          reason: 'the channel key to tune in the station after, on its '
              'page, not the resting screen');
      final after = Stations.bySlug(app.audio.currentStation.value!.slug);
      await expectPlays(app, after, since: channelAt);
    });
  });

  group('Background pictures', () {
    List<ServedRequest> batchRequests() => [
          for (final request in server.requests)
            if (request.path == '/api/v1/background-images/') request,
        ];
    Set<int> batch(int number) =>
        StationCatalog.pictureBatches[number].toSet();
    int? batchOf(TvPicture? picture) =>
        [0, 1].where((n) => batch(n).contains(picture?.id)).firstOrNull;
    DateTime? loadedAt(TvPicture picture) => server.requests
        .where((r) => r.path == '/images/picture-${picture.id}.png')
        .firstOrNull
        ?.at;

    test(
        'the season\'s pictures come a batch at a time; the next batch, '
        'asked for ahead in the same order with its first picture loaded, '
        'takes over once every picture has shown, behind the list too',
        (app) async {
      final gallery = TvBackgroundGallery.instance;
      await gallery.refresh();
      await app.waitFor(() => batchOf(gallery.current) != null,
          reason: 'a picture of the season on screen');

      /// Advances, letting the next batch arrive, until it takes over;
      /// the pictures of the batch on screen that showed until then.
      Future<Set<int>> walkBatch() async {
        final from = batchOf(gallery.current)!;
        final shown = {gallery.current!.id};
        for (var n = 0; n < 12 && batchOf(gallery.current) == from; n++) {
          await app.pumpFor(const Duration(milliseconds: 500));
          gallery.advance();
          if (batchOf(gallery.current) == from) shown.add(gallery.current!.id);
        }
        final picture = gallery.current!;
        expect(batchOf(picture), 1 - from,
            reason: 'the next batch took over, after $shown');
        expect(loadedAt(picture)?.isBefore(DateTime.now()), isTrue,
            reason: 'its first picture was loaded before it showed');
        return shown;
      }

      // The batch on screen showed some pictures before this test.
      await walkBatch();
      final whole = batchOf(gallery.current)!;
      expect(await walkBatch(), batch(whole),
          reason: 'every picture of a batch shows before the next batch');
      final picture = gallery.current!;
      await app.waitFor(
          () => find
              .byWidgetPredicate(
                  (w) => w is TvGalleryPicture && w.url == picture.url)
              .evaluate()
              .isNotEmpty,
          reason: 'the new batch\'s picture behind the list');

      final first = batchRequests().first.query;
      expect((first['season'], first['batch'], first['seed']),
          ('current', '0', null),
          reason: 'a new walk asks for today\'s season in the hour\'s order');
      final requests = batchRequests().map((r) => r.query).toList();
      expect(requests.map((q) => (q['batch'], q['seed'])),
          contains(('1', StationCatalog.pictureSeed)),
          reason: 'the next batch is asked for in the same order');
      final walksAgain = requests.skip(1).where((q) => q['batch'] == '0');
      expect(walksAgain.map((q) => q['seed']), everyElement(isNull),
          reason: 'after the last batch a new walk starts');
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

  group('Switching stations', () {
    test(
        'five quick presses of next show each station at once; each one '
        'cancels the load before it, and the last station plays', (app) async {
      // A mobile network's round trip on the streams.
      server.conditions.set(
        const Link(latency: Duration(milliseconds: 300)),
        origins: [Origin.hls, Origin.mp3],
      );
      final tunedAt = await app.pressCard(Stations.alpha);
      await expectPlays(app, Stations.alpha, since: tunedAt);

      // What the TV shows: the station picked, from the press's own frame
      // until the player has it, then the player's.
      String? shown() => (TvPlaybackSteps.picked ??
              app.audio.currentStation.valueOrNull)
          ?.slug;

      // The remote's next key 100 ms apart, without a frame drawn in
      // between, which a busy TV could make last longer than that.
      final presses = QuickPresses();
      for (var press = 0; press < 5; press++) {
        final next = app.audio.stationDataService.getNextStation(shown()!)!;
        final at = DateTime.now();
        await app.tester.sendKeyEvent(LogicalKeyboardKey.mediaTrackNext,
            platform: 'android');
        presses.add(Stations.bySlug(next.slug), at);
        expect(shown(), next.slug,
            reason: 'press ${press + 1} shows its station at once');
        await Future<void>.delayed(const Duration(milliseconds: 100));
      }

      // The last station plays: its playlist and a segment or two, each a
      // 300 ms round trip.
      final timing = await app.timeStart('five quick nexts (TV)',
          presses.last,
          since: presses.lastAt, within: const Duration(seconds: 5));
      debugPrint(timing.summary);
      await app.expectAudioAdvances(const Duration(seconds: 3));
      // The TV's player page asks for the song history of what it shows.
      presses.expectPassedOverCancelled(server, songHistory: false);
    });
  });

  group('Șemineu', () {
    // Late: read once the app runs, which registers what they need.
    late final fireplace = TvFireplace.instance;
    late final settings = TvFireplaceSettings.instance;

    bool onPlayButton(RadioApp app) =>
        const {'Pauză', 'Redă'}.contains(focusedButton(app));

    /// From the station page's buttons up to its corner, on "Toate
    /// posturile" (or from a button of the corner Left to it), then Right
    /// to [name].
    Future<void> reachCorner(RadioApp app, String name) async {
      if (onPlayButton(app)) {
        await app.pressRemoteUntil(LogicalKeyboardKey.arrowUp,
            () => app.focusedLabel == 'Toate posturile',
            reason: 'the focus to reach the corner', presses: 3);
      }
      await app.pressRemoteUntil(LogicalKeyboardKey.arrowLeft,
          () => app.focusedLabel == 'Toate posturile',
          reason: 'the corner\'s first button', presses: 8);
      await app.pressRemoteUntil(LogicalKeyboardKey.arrowRight,
          () => focusedButton(app) == name,
          reason: 'the focus to reach $name', presses: 8);
    }

    /// Alpha plays, its page open, play in focus.
    Future<void> playAlpha(RadioApp app) async {
      final pressedAt = await app.pressCard(Stations.alpha);
      await expectPlays(app, Stations.alpha, since: pressedAt);
      await app.waitFor(() => onPlayButton(app),
          reason: 'the station page to open, play in focus');
    }

    /// Settings from the page's corner, on "Afișare"'s "Șemineu" row,
    /// which says [summary].
    Future<void> openSettingsOnFireplace(RadioApp app, String summary) async {
      await reachCorner(app, 'Setări');
      await app.pressRemote(LogicalKeyboardKey.select);
      await app.waitFor(() => find.byType(TvSettings).evaluate().isNotEmpty,
          reason: 'Settings to open');
      await app.pressRemoteUntil(LogicalKeyboardKey.arrowDown,
          () => app.focusedLabel == 'Șemineu, $summary',
          reason: '"Afișare" to say the fireplace is "$summary"', presses: 10);
    }

    /// The fire's files the app asked the server for since [since].
    List<String> fireDownloads(DateTime since) => [
          for (final request in server.requests)
            if (!request.at.isBefore(since) &&
                (request.path.startsWith('/images/fireplace') &&
                        request.path.endsWith('.mp4') ||
                    request.path == FakeRadioServer.fireCracklePath))
              request.path,
        ];

    /// The fire's videos in the app's cache folder.
    Future<List<String>> cachedVideos() async {
      final folder = Directory(
          '${(await getApplicationCacheDirectory()).path}/background_videos');
      if (!folder.existsSync()) return const [];
      return [
        for (final file in folder.listSync())
          if (file.path.endsWith('.mp4')) file.uri.pathSegments.last,
      ];
    }

    Future<void> expectCrackle(RadioApp app, {required bool plays,
        required String reason}) =>
        app.waitFor(
          () =>
              fireplace.soundIsPlaying == plays &&
              (plays
                  ? fireplace.soundVolume ==
                      TvFireplaceSoundLevel.quiet.share
                  : fireplace.soundVolume == 0),
          reason: reason,
          timeout: const Duration(seconds: 10),
        );

    /// A fresh install's: the button shown, the fire out, its sound
    /// "Încet".
    void restoreDefaults() {
      if (settings.isOn) settings.toggle();
      if (!settings.isAvailable) settings.setAvailable(true);
      if (settings.soundLevel != TvFireplaceSoundLevel.quiet) {
        settings.setSoundLevel(TvFireplaceSoundLevel.quiet);
      }
    }

    test(
        'a fresh install shows the flame button in both corners, the fire '
        'out: nothing downloads until it is pressed', (app) async {
      final since = DateTime.now();
      expect(settings.isAvailable, isTrue, reason: 'shown by default');
      expect(settings.isOn, isFalse, reason: 'the fire out until pressed');

      await playAlpha(app);
      await reachCorner(app, 'Pornește șemineul');
      await app.pressRemote(LogicalKeyboardKey.arrowRight);
      expect(focusedButton(app), 'Somn',
          reason: 'the fireplace stands before the sleep timer');

      await app.tester.binding.handlePopRoute();
      await app.waitFor(() => app.focusedCardSlug == Stations.alpha.slug,
          reason: 'Back to go back to the list');
      await app.pressRemoteUntil(LogicalKeyboardKey.arrowUp,
          () => onNowPlaying(app, Stations.alpha),
          reason: 'Up from the rows to reach what plays', presses: 12);
      await app.pressRemote(LogicalKeyboardKey.arrowUp);
      expect(focusedButton(app), 'Setări');
      await app.pressRemote(LogicalKeyboardKey.arrowLeft);
      expect(focusedButton(app), 'Pornește șemineul',
          reason: 'on the list, the fireplace stands before Settings');

      expect(fireplace.isShowing, isFalse);
      expect(fireDownloads(since), isEmpty,
          reason: 'nothing downloads while the fire is out');
    });

    test(
        'pressed, the fire downloads into the app\'s cache first, then shows '
        'and crackles, under the radio and while it pauses; silent at '
        '"Oprit", put out and out of the app; lit again, it comes from the '
        'cache', (app) async {
      final since = DateTime.now();
      try {
        await playAlpha(app);
        expect(fireplace.soundIsPlaying, isFalse,
            reason: 'no fire before it is pressed');

        await reachCorner(app, 'Pornește șemineul');
        await app.pressRemote(LogicalKeyboardKey.select);
        await app.waitFor(() => focusedButton(app) == 'Șemineu pornit',
            reason: 'the button to say the fire burns, once downloaded');
        await app.waitFor(() => fireplace.isShowing,
            reason: 'the fire to show from its downloaded file');
        expect(fireDownloads(since), [
          FakeRadioServer.fireplaceVideoPath,
          FakeRadioServer.fireCracklePath,
        ], reason: 'its video and its sound, each downloaded once');
        final cache = (await getApplicationCacheDirectory()).path;
        expect(fireplace.videoFile, startsWith(cache),
            reason: 'played from the app\'s cache, never streamed');
        expect(find.byType(TvFireplaceBackdrop), findsWidgets);
        await expectCrackle(app,
            plays: true, reason: 'the crackle to play quietly under the radio');

        // The radio paused: the crackle goes on, alone, past a fade.
        await app.pressRemote(LogicalKeyboardKey.arrowDown);
        expect(focusedButton(app), 'Pauză');
        await app.pressRemote(LogicalKeyboardKey.select);
        await app.waitFor(() => !app.audio.playbackState.value.playing,
            reason: 'the radio to pause');
        await app.pumpFor(const Duration(seconds: 2));
        expect(fireplace.soundIsPlaying, isTrue,
            reason: 'the crackle goes on while the radio pauses');
        expect(fireplace.soundVolume, TvFireplaceSoundLevel.quiet.share,
            reason: 'at its level, as under the radio');
        await app.pressRemote(LogicalKeyboardKey.select);
        await expectPlays(app, Stations.alpha, since: DateTime.now());
        await expectCrackle(app,
            plays: true, reason: 'the crackle to go on under the radio');

        // "Sunet șemineu" at "Oprit": the fire burns without a sound.
        settings.setSoundLevel(TvFireplaceSoundLevel.off);
        await expectCrackle(app,
            plays: false, reason: 'the crackle to stop at "Oprit"');
        expect(fireplace.isShowing, isTrue,
            reason: 'the fire still burns, without a sound');
        settings.setSoundLevel(TvFireplaceSoundLevel.quiet);
        await expectCrackle(app,
            plays: true, reason: 'the crackle to come back at "Încet"');

        // Put out from the corner: no fire, no crackle, the radio plays on.
        await reachCorner(app, 'Șemineu pornit');
        await app.pressRemote(LogicalKeyboardKey.select);
        await app.waitFor(() => focusedButton(app) == 'Pornește șemineul',
            reason: 'the button to say it lights the fire');
        await app.waitFor(() => !fireplace.isShowing,
            reason: 'the fire to go out');
        await expectCrackle(app,
            plays: false, reason: 'the crackle to go out with the fire');
        expect(app.audio.playbackState.value.playing, isTrue,
            reason: 'the radio plays on');

        await app.pressRemote(LogicalKeyboardKey.select);
        await app.waitFor(() => focusedButton(app) == 'Șemineu pornit',
            reason: 'a second press to light it again');
        await expectCrackle(app,
            plays: true, reason: 'the crackle to come back with the fire');
        expect(fireDownloads(since), hasLength(2),
            reason: 'lit again from the cache: nothing downloaded again');

        // Out of the app: silent; back in it, the crackle comes back.
        await app.inBackground(() => expectCrackle(app,
            plays: false, reason: 'the crackle to stop out of the app'));
        await expectCrackle(app,
            plays: true, reason: 'the crackle to come back with the app');
      } finally {
        restoreDefaults();
      }
    });

    test(
        'Settings hide the flame button, the fire with it; its section shows '
        'it again', (app) async {
      try {
        await playAlpha(app);
        await openSettingsOnFireplace(app, 'Oprit');
        await app.pressRemote(LogicalKeyboardKey.select);
        await app.waitFor(() => app.focusedLabel == 'Buton șemineu, Afișat',
            reason: 'the section to open on its button, shown by default');
        expect(find.text('Încet'), findsOneWidget,
            reason: 'the crackle is quiet by default');

        await app.pressRemote(LogicalKeyboardKey.select);
        await app.pressRemoteUntil(
            LogicalKeyboardKey.arrowDown, () => app.focusedLabel == 'Ascuns',
            reason: 'the choices to offer "Ascuns"', presses: 3);
        await app.pressRemote(LogicalKeyboardKey.select);
        await app.waitFor(() => app.focusedLabel == 'Buton șemineu, Ascuns',
            reason: 'the choice to close back onto the section');
        expect(find.text('Sunet șemineu'), findsNothing,
            reason: 'no sound without the fire');
        expect(find.textContaining('nu mai apare'), findsOneWidget);

        await app.pressRemoteUntil(
            LogicalKeyboardKey.arrowDown, () => app.focusedLabel == 'Gata',
            reason: 'the section to end with "Gata"', presses: 4);
        await app.pressRemote(LogicalKeyboardKey.select);
        await app.waitFor(() => app.focusedLabel == 'Șemineu, Ascuns',
            reason: '"Gata" to close the section, its row saying so');
        await app.tester.binding.handlePopRoute();
        await app.waitFor(() => find.byType(TvSettings).evaluate().isEmpty,
            reason: 'Back to close Settings');
        expect(find.byType(TvFireplaceButton), findsNothing,
            reason: 'no flame button in the corner');
      } finally {
        restoreDefaults();
      }
    });

    test(
        'a new fireplace in the list replaces the old files; one that fails '
        'to download leaves the fire out, says so, and comes with a later '
        'try', (app) async {
      final retryDelays = fireplace.retryDelays;
      try {
        expect(
            (await cachedVideos()).where((n) => n.endsWith('-fireplace.mp4')),
            hasLength(1),
            reason: 'the first fire, kept in the cache');

        // The editor lists another fire, while the fire is out.
        server.fireplaceVersion = 2;
        final newVideo = server.fireplaceVideoPathNow;
        server.failingMediaPaths.add(newVideo);
        await fireplace.refresh();
        expect(await cachedVideos(), isEmpty,
            reason: 'the old fire\'s video goes from the cache');

        fireplace.retryDelays = const [Duration(seconds: 3)];
        await playAlpha(app);
        await reachCorner(app, 'Pornește șemineul');
        await app.pressRemote(LogicalKeyboardKey.select);
        await app.waitFor(
            () =>
                focusedButton(app) == 'Nu s-a descărcat · Reîncearcă',
            reason: 'the button to say the download failed');
        expect(fireplace.isShowing, isFalse, reason: 'no fire without files');
        expect(fireplace.videoController, isNull,
            reason: 'never streamed from the network');

        // Settings say it too.
        await openSettingsOnFireplace(app, 'Nu s-a descărcat');
        await app.pressRemote(LogicalKeyboardKey.select);
        await app.waitFor(() => app.focusedLabel == 'Buton șemineu, Afișat',
            reason: 'the section to open');
        expect(find.textContaining('nu s-a putut descărca'), findsOneWidget,
            reason: 'a short message says why the fire is out');
        await app.tester.binding.handlePopRoute();
        await app.waitFor(
            () => app.focusedLabel?.startsWith('Șemineu, ') ?? false,
            reason: 'Back to close the section');
        await app.tester.binding.handlePopRoute();
        await app.waitFor(() => find.byType(TvSettings).evaluate().isEmpty,
            reason: 'Back to close Settings');

        // The server heals: a later try brings the fire, unasked.
        server.failingMediaPaths.clear();
        await app.waitFor(() => fireplace.isShowing,
            reason: 'a later try to download the fire and show it',
            timeout: const Duration(seconds: 30));
        expect(fireplace.files, TvFireplaceFiles.ready);
        expect(server.requests.where((r) => r.path == newVideo).length,
            greaterThanOrEqualTo(2),
            reason: 'tried, failed, tried again');
        final videos = await cachedVideos();
        expect(videos, hasLength(1));
        expect(videos.single, endsWith('-fireplace-2.mp4'),
            reason: 'only the new fire is kept');
      } finally {
        fireplace.retryDelays = retryDelays;
        restoreDefaults();
        server.fireplaceVersion = 1;
        await fireplace.refresh();
      }
    });

    /// The names under the station page's buttons that show now, even
    /// faintly.
    List<String> namesShown() => [
          for (final element in find
              .descendant(
                  of: find.byType(TvNameUnder), matching: find.byType(Text))
              .evaluate())
            if (shownPart(element) > 0) (element.widget as Text).data!,
        ];

    test(
        'one name at a time under the corner, the flame button\'s saying how '
        'far its download is; unfocused, its spinner says it', (app) async {
      try {
        await playAlpha(app);
        // A fire not downloaded yet, over a slow link: its download lasts.
        server.fireplaceVersion = 3;
        await fireplace.refresh();
        server.conditions.set(const Link(bytesPerSecond: 16000),
            origins: [Origin.images]);

        await reachCorner(app, 'Pornește șemineul');
        await app.pressRemote(LogicalKeyboardKey.select);
        await app.waitFor(
            () =>
                focusedButton(app)?.startsWith('Se descarcă șemineul · ') ??
                false,
            reason: 'the button\'s name to say how far the download is');
        expect(namesShown(), [focusedButton(app)],
            reason: 'only its name shows');

        // Left and back, frame by frame: the name leaving goes before the
        // one coming shows (the long download one reaches under "Ascunde
        // butoanele").
        for (final key in [
          LogicalKeyboardKey.arrowLeft,
          LogicalKeyboardKey.arrowRight,
        ]) {
          await app.tester.sendKeyEvent(key, platform: 'android');
          for (var frame = 0; frame < 25; frame++) {
            await app.tester.pump(const Duration(milliseconds: 16));
            expect(namesShown().length, lessThanOrEqualTo(1),
                reason: 'two names under the corner: ${namesShown()}');
          }
          expect(namesShown(), [focusedButton(app)],
              reason: 'the focused button\'s name, alone');
        }

        await app.pressRemote(LogicalKeyboardKey.arrowLeft);
        expect(focusedButton(app), 'Ascunde butoanele');
        expect(fireplace.files, TvFireplaceFiles.downloading);
        expect(
            find.descendant(
                of: find.descendant(
                    of: find.byType(TvPlayerPane),
                    matching: find.byType(TvFireplaceButton)),
                matching: find.byType(CircularProgressIndicator)),
            findsOneWidget,
            reason: 'unfocused, its spinner says it downloads');
      } finally {
        server.conditions.restore();
        restoreDefaults();
        server.fireplaceVersion = 1;
        await fireplace.refresh();
      }
    });

    /// The streamed fire's requests since [since] that stream it: its
    /// playlists and the byte ranges of its files.
    List<ServedRequest> fireStream(DateTime since) => [
          for (final request in server.requests)
            if (!request.at.isBefore(since) &&
                request.path.startsWith(FakeRadioServer.fireHlsFolder) &&
                (request.path.endsWith('.m3u8') || request.range != null))
              request,
        ];

    /// The streamed fire's files downloaded whole since [since].
    List<String> fireFileDownloads(DateTime since) => [
          for (final request in server.requests)
            if (!request.at.isBefore(since) &&
                request.path.startsWith(FakeRadioServer.fireHlsFolder) &&
                !request.path.endsWith('.m3u8') &&
                request.range == null)
              request.path,
        ];

    test(
        'with a stream, the fire shows at once while its file downloads, '
        'its crackle first; the file takes the stream\'s place where a loop '
        'ends, drawn under it first, and lit again it plays without the '
        'network', (app) async {
      try {
        // The backend streams the fire now; it is out, so the old files go.
        server.fireplaceStreams = true;
        await fireplace.refresh();
        final tv = await TvVideoCapabilities.current();
        final kept = TvVideoQualityChoice.nameFor(tv);
        debugPrint('Șemineu: $tv keeps $kept');
        await playAlpha(app);
        await reachCorner(app, 'Pornește șemineul');
        // Held, under the cache's 20 s wait for an answer.
        server.holdsFireVideoDownloads = true;
        final since = DateTime.now();
        await app.pressRemote(LogicalKeyboardKey.select);
        await app.waitFor(
            () =>
                fireplace.isShowing &&
                fireplace.files == TvFireplaceFiles.streaming,
            reason: 'the fire to show at once, from its stream');
        expect(fireplace.videoFile, isNull, reason: 'no file here yet');
        expect(fireStream(since).where((r) => r.range != null), isNotEmpty,
            reason: 'the stream reads the file by byte range');
        await app.waitFor(() => focusedButton(app) == 'Șemineu pornit',
            reason: 'the button lit, no spinner, while the fire streams');
        await expectCrackle(app,
            plays: true, reason: 'the crackle, downloaded first, to play');

        // The file comes: it takes the stream's place where a loop ends.
        server.holdsFireVideoDownloads = false;
        var drawnUnder = false;
        var gone = false;
        await app.waitFor(
          () {
            drawnUnder |= fireplace.incomingVideoController != null;
            gone |= !fireplace.isShowing;
            return fireplace.files == TvFireplaceFiles.ready;
          },
          reason: 'the file kept to take the stream\'s place',
          timeout: const Duration(seconds: 30),
        );
        expect(drawnUnder, isTrue,
            reason: 'the file\'s picture waited under the stream');
        expect(gone, isFalse, reason: 'the fire never left the screen');
        expect(fireplace.videoFile, endsWith('-$kept.mp4'),
            reason: 'the quality this TV keeps, from the app\'s cache');
        expect(fireplace.videoStream, isNull);
        expect(fireFileDownloads(since), [
          FakeRadioServer.fireHlsCracklePath,
          '${FakeRadioServer.fireHlsFolder}/$kept.mp4',
        ], reason: 'the crackle first, then the video, each once');
        final streamed = fireStream(since).length;
        await app.pumpFor(const Duration(seconds: 3));
        expect(fireStream(since), hasLength(streamed),
            reason: 'the video no longer touches the network');
        final videos = await cachedVideos();
        expect(videos, hasLength(1), reason: 'only the quality kept: $videos');

        // Out and lit again: from its file, nothing streamed or fetched.
        final relit = DateTime.now();
        await reachCorner(app, 'Șemineu pornit');
        await app.pressRemote(LogicalKeyboardKey.select);
        await app.waitFor(() => !fireplace.isShowing,
            reason: 'the fire to go out');
        await app.pressRemote(LogicalKeyboardKey.select);
        await app.waitFor(() => fireplace.isShowing,
            reason: 'the fire to show again');
        expect(fireplace.files, TvFireplaceFiles.ready);
        expect(fireplace.videoFile, endsWith('-$kept.mp4'));
        expect(
            server.requests.where((r) =>
                !r.at.isBefore(relit) &&
                r.path.startsWith(FakeRadioServer.fireHlsFolder)),
            isEmpty,
            reason: 'lit again from its files, without the network');
      } finally {
        server.holdsFireVideoDownloads = false;
        restoreDefaults();
        server.fireplaceStreams = false;
        await fireplace.refresh();
      }
    });
  });

  // Last: its link becomes the activity's intent, which every later
  // test's launch would open again (app_links' initial link).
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
