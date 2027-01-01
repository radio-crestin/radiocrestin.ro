import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math';

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_markdown_plus/flutter_markdown_plus.dart';
import 'package:flutter_chrome_cast/flutter_chrome_cast.dart'
    show GoogleCastMusicMediaMetadata;
import 'package:flutter_svg/flutter_svg.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:radio_crestin/appAudioHandler.dart';
import 'package:radio_crestin/services/android_auto_browse.dart';

import 'package:get_it/get_it.dart';
import 'package:radio_crestin/components/FullAudioPlayer.dart';
import 'package:radio_crestin/components/MiniAudioPlayer.dart';
import 'package:radio_crestin/components/StationsList.dart';
import 'package:radio_crestin/pages/HomeCategoriesPage.dart';
import 'package:radio_crestin/pages/SettingsPage.dart';
import 'package:radio_crestin/pages/StationFilterPage.dart';
import 'package:radio_crestin/services/announcement.dart';
import 'package:radio_crestin/services/announcement_hide_rules.dart';
import 'package:radio_crestin/pages/StoryViewerPage.dart';
import 'package:radio_crestin/services/announcements_service.dart';
import 'package:radio_crestin/services/home_promo_slot.dart';
import 'package:radio_crestin/services/story.dart';
import 'package:radio_crestin/services/story_cta.dart';
import 'package:radio_crestin/services/story_deep_link.dart';
import 'package:radio_crestin/utils.dart';
import 'package:radio_crestin/widgets/story_comments.dart';
import 'package:radio_crestin/widgets/story_overlay.dart';
import 'package:radio_crestin/services/story_schedule.dart';
import 'package:radio_crestin/services/story_viewer_controller.dart';
import 'package:radio_crestin/services/api_maintenance.dart';
import 'package:radio_crestin/services/home_display.dart';
import 'package:radio_crestin/services/playlist_controller.dart';
import 'package:radio_crestin/theme.dart';
import 'package:radio_crestin/widgets/cast_button.dart';
import 'package:radio_crestin/widgets/announcement_banner.dart';
import 'package:radio_crestin/widgets/announcement_card.dart';
import 'package:radio_crestin/widgets/announcement_icons.dart';
import 'package:radio_crestin/widgets/animated_play_button.dart';
import 'package:radio_crestin/widgets/announcement_theme_colors.dart';
import 'package:radio_crestin/widgets/inline_markdown.dart';
import 'package:radio_crestin/widgets/lyrics_sheet.dart';
import 'package:radio_crestin/widgets/maintenance_notice.dart';
import 'package:radio_crestin/widgets/playlist_player_section.dart';
import 'package:radio_crestin/widgets/shrink_to_fit_text.dart';
import 'package:radio_crestin/widgets/review_email_field.dart';
import 'package:radio_crestin/widgets/station_reviews_modal.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:url_launcher_platform_interface/url_launcher_platform_interface.dart';
import 'package:webview_flutter/webview_flutter.dart';
import 'package:youtube_player_iframe/youtube_player_iframe.dart';

import 'harness/announcement_fixtures.dart';
import 'harness/announcement_hide_rule_cases.dart';
import 'harness/fake_cast_service.dart';
import 'harness/fake_radio_server.dart';
import 'harness/network_conditions.dart';
import 'harness/quick_presses.dart';
import 'harness/recording_launcher.dart';
import 'harness/start_timing.dart';
import 'harness/radio_app.dart';
import 'harness/station_catalog.dart';
import 'harness/story_fixtures.dart';

/// Checks that the player applies [decibels] of station gain: an
/// attenuation in its volume, a boost in Android's loudness enhancer (the
/// other platforms have none, and play it at 0 dB).
void expectStreamGain(RadioApp app, double decibels) {
  final audio = app.audio;
  expect(audio.streamGainDb, decibels, reason: 'the gain applied');
  final attenuation = decibels < 0 ? pow(10, decibels / 20) : 1.0;
  expect(audio.player.volume,
      closeTo(audio.listenerVolume.value * attenuation, 1e-6),
      reason: 'the volume turns the station down');
  final enhancer = audio.loudnessEnhancer;
  if (!Platform.isAndroid) {
    expect(enhancer, isNull, reason: 'no gain stage but on Android');
    return;
  }
  expect(enhancer?.enabled, decibels > 0, reason: 'the boost is on');
  expect(enhancer?.targetGain, decibels > 0 ? decibels : 0,
      reason: 'the boost');
}

/// The app's core flows, end to end, on good and bad networks. How the
/// harness works and how to add a test: README.md next to this file.
void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();

  late FakeRadioServer server;
  setUpAll(() async {
    server = await FakeRadioServer.start();
    // The first test launches the app, on an API this slow.
    server.conditions.set(
      const Link(latency: Duration(seconds: 3)),
      origins: [Origin.api],
    );
  });
  tearDownAll(() => server.close());

  void test(
    String description,
    Future<void> Function(RadioApp app) body, {
    bool skip = false,
    Timeout timeout = const Timeout(Duration(minutes: 3)),
  }) =>
      e2eTest(description, body,
          server: () => server, skip: skip, timeout: timeout);

  group('Start', () {
    test('shows every station, even when the API answers slowly',
        (app) async {
      for (final station in Stations.all) {
        final row = await app.showStation(station);
        expect(row, findsOneWidget, reason: app.describe());
      }
      await app.expectSilent();
    });
  });

  group('Playback', () {
    test('tapping a station plays it', (app) async {
      final tappedAt = await app.tapStation(Stations.alpha);
      await app.expectPlaying(Stations.alpha, since: tappedAt);
    });

    test('pause silences the station and play resumes it', (app) async {
      await app.expectPlaying(Stations.alpha,
          since: await app.tapStation(Stations.alpha));

      await app.tapMiniPlayerButton();
      await app.expectSilent();

      final resumedAt = DateTime.now();
      await app.tapMiniPlayerButton();
      await app.expectPlaying(Stations.alpha, since: resumedAt);
    });

    test('tapping another station switches the audio to it', (app) async {
      await app.expectPlaying(Stations.alpha,
          since: await app.tapStation(Stations.alpha));

      final switchedAt = await app.tapStation(Stations.beta);
      await app.expectPlaying(Stations.beta, since: switchedAt);
      await app.pumpFor(const Duration(seconds: 2));
      final settledAt = DateTime.now();
      await app.pumpFor(const Duration(seconds: 6));
      expect(server.mediaBytesSent(Stations.alpha, since: settledAt), 0,
          reason: 'the previous station stopped streaming');
    });

    test('"Preferă MP3" moves the station to MP3 and back',
        (app) async {
      await app.expectPlaying(Stations.alpha,
          since: await app.tapStation(Stations.alpha));
      await app.openSettings();
      await app.toggleSetting('Mod dezvoltator');

      final mp3At = await app.toggleSetting('Preferă MP3');
      await app.expectPlayingFrom(Stations.alpha, Origin.mp3, since: mp3At);

      final hlsAt = await app.toggleSetting('Preferă MP3');
      await app.expectPlayingFrom(Stations.alpha, Origin.hls, since: hlsAt);
    });

    test('playing a search result ends the search', (app) async {
      await app.tapTooltip('Caută posturi sau melodii');
      await app.pumpFor(const Duration(seconds: 1));
      await app.tester.enterText(find.byType(TextField), Stations.beta.title);
      await app.pumpFor(const Duration(seconds: 1));

      final tappedAt = await app.tapStation(Stations.beta);
      await app.waitFor(() => find.byType(TextField).evaluate().isEmpty,
          reason: 'the search field to give the app bar back');
      expect(find.byTooltip('Caută posturi sau melodii').hitTestable(),
          findsOneWidget,
          reason: 'the search button is back');
      await app.expectPlaying(Stations.beta, since: tappedAt);
    });

    test('a station with only an MP3 stream plays it', (app) async {
      final tappedAt = await app.tapStation(Stations.gamma);
      await app.expectPlaying(Stations.gamma, since: tappedAt);
    });

    test("the origin's HLS plays at full volume: it carries the gain",
        (app) async {
      await app.expectPlaying(Stations.alpha,
          since: await app.tapStation(Stations.alpha));
      expectStreamGain(app, 0);
    });

    test('a quiet MP3 station is turned up where the platform can',
        (app) async {
      await app.expectPlaying(Stations.gamma,
          since: await app.tapStation(Stations.gamma));
      expectStreamGain(app, Stations.gamma.audioGainDb);

      await app.tapStation(Stations.audioPlaylist);
      await app.waitFor(() => app.audio.streamGainDb == 0,
          reason: 'a playlist item to play as it is');
      expectStreamGain(app, 0);
    });

    test('next and previous in the full player switch stations',
        (app) async {
      await app.expectPlaying(Stations.alpha,
          since: await app.tapStation(Stations.alpha));
      await app.openFullPlayer();

      final nextAt = await app.tapTooltip('Postul următor');
      await app.waitFor(() => app.currentStation != Stations.alpha,
          reason: 'next to change the station');
      await app.expectPlaying(app.currentStation, since: nextAt);

      await app.expectPlaying(Stations.alpha,
          since: await app.tapTooltip('Postul anterior'));
    });

    test(
        'five quick presses of next show each station at once; each one '
        'cancels the load before it, and the last station plays', (app) async {
      // A mobile network's round trip on the streams.
      server.conditions.set(
        const Link(latency: Duration(milliseconds: 300)),
        origins: [Origin.hls, Origin.mp3],
      );
      await app.expectPlaying(Stations.alpha,
          since: await app.tapStation(Stations.alpha));
      await app.openFullPlayer();

      // Taps 100 ms apart, as a quick finger: without drawing a frame in
      // between, which a busy device could make last longer than that.
      final next = find.byTooltip('Postul următor').hitTestable();
      final presses = QuickPresses();
      for (var press = 0; press < 5; press++) {
        final after = app.audio.stationDataService
            .getNextStation(app.currentStation.slug)!;
        final at = DateTime.now();
        await app.tester.tap(next);
        presses.add(Stations.bySlug(after.slug), at);
        expect(app.currentStation, presses.last,
            reason: 'press ${press + 1} shows its station at once');
        await Future<void>.delayed(const Duration(milliseconds: 100));
      }

      // The last station plays: its playlist and a segment or two, each a
      // 300 ms round trip.
      final timing = await app.timeStart('five quick nexts', presses.last,
          since: presses.lastAt, within: const Duration(seconds: 5));
      debugPrint(timing.summary);
      await app.expectAudioAdvances(const Duration(seconds: 3));
      presses.expectPassedOverCancelled(server, songHistory: true);
    });
  });

  group('Cast', () {
    test(
        'connecting a Chromecast plays the paused station on the TV, '
        'with its song, and disconnecting leaves it silent', (app) async {
      final station = Stations.alpha;
      await app.expectPlaying(station, since: await app.tapStation(station));
      await app.tapMiniPlayerButton();
      await app.expectSilent();
      await app.openFullPlayer();

      final button = find.byType(PlayerCastButton).hitTestable();
      expect(app.tester.getSize(button).shortestSide,
          greaterThanOrEqualTo(kMinInteractiveDimension),
          reason: 'the cast button takes touches over 48 pt at least');
      final icon = app.tester.widget<Icon>(
          find.descendant(of: button, matching: find.byType(Icon)));
      expect(icon.size, greaterThanOrEqualTo(28),
          reason: 'the cast icon is larger than the 22 pt it was');

      await app.tester.tap(button);
      await app.pumpFor(const Duration(seconds: 1));
      final connectedAt = DateTime.now();
      await app.tapText(FakeCastService.device.friendlyName);

      await app.waitFor(() => app.cast.playing != null,
          reason: 'the TV to play without another tap',
          timeout: const Duration(seconds: 10));
      final media = app.cast.playing!;
      expect(media.contentId, startsWith(server.catalog.mp3Url(station)),
          reason: 'the TV plays the MP3 stream: audio-only Cast devices '
              "can't play HLS");
      final metadata = media.metadata! as GoogleCastMusicMediaMetadata;
      expect(
        (metadata.albumName, metadata.title, metadata.artist),
        (station.title, station.songTitle, station.songArtist),
        reason: 'the TV shows the station, the song and its artist',
      );
      expect(metadata.images?.first.url.toString(),
          server.catalog.imageUrl('cover-${station.slug}'),
          reason: "the TV shows the song's artwork");
      expect(app.audio.playbackState.value.playing, isTrue,
          reason: 'the phone shows the station playing, on the TV');

      // The phone itself stays silent: the TV plays the stream.
      await app.pumpFor(const Duration(seconds: 2));
      final castingAt = DateTime.now();
      await app.pumpFor(const Duration(seconds: 4));
      expect(app.audio.player.playing, isFalse,
          reason: 'the phone plays nothing while the TV does');
      expect(server.mediaBytesSent(station, since: castingAt), 0,
          reason: "the phone doesn't stream while casting");
      expect(connectedAt.isBefore(castingAt), isTrue);

      await app.tester.tap(button);
      await app.pumpFor(const Duration(seconds: 1));
      await app.tapText('Deconectează');
      await app.waitFor(() => !app.cast.isCasting.value,
          reason: 'the Chromecast to disconnect');
      await app.expectSilent();
    });
  });

  group('Lyrics', () {
    Finder lyricsChip() => find.byType(LyricsChip).hitTestable();

    test(
        'a song with lyrics opens them from the full player, the line '
        'sung lit, and the close button closes them', (app) async {
      final station = Stations.beta;
      await app.expectPlaying(station, since: await app.tapStation(station));
      await app.openFullPlayer();
      await app.waitFor(() => lyricsChip().evaluate().isNotEmpty,
          reason: 'the "Versuri" chip over the artwork');
      final chipSize = app.tester.getSize(lyricsChip());
      expect(chipSize.height, greaterThanOrEqualTo(kMinInteractiveDimension),
          reason: 'the chip takes touches 48 pt tall');

      await app.tester.tap(lyricsChip());
      final lines = StationCatalog.lyricLines(station);
      // The lines on screen, by their index; which ones depends on how far
      // into the song the listener is.
      List<int> shownLines() => [
            for (final (i, line) in lines.indexed)
              if (app.showsText(line)) i,
          ];
      bool showsSynced() =>
          find.byType(SyncedLyricsView).evaluate().isNotEmpty &&
          shownLines().length >= 2;
      final until = DateTime.now().add(const Duration(seconds: 20));
      while (!showsSynced() && DateTime.now().isBefore(until)) {
        await app.pumpFor(const Duration(milliseconds: 200));
      }
      final spinner = find.descendant(
          of: find.byType(LyricsSheet),
          matching: find.byType(CircularProgressIndicator));
      expect(showsSynced(), isTrue,
          reason: 'the synced lyrics to show; plain: '
              '${find.byType(PlainLyricsView).evaluate().isNotEmpty}, '
              'loading: ${spinner.evaluate().isNotEmpty}, '
              'failed: ${app.showsText('Nu am putut încărca versurile.')}, '
              'none: ${app.showsText('Melodia aceasta nu are versuri.')}, '
              'lines: ${shownLines()}; ${app.describe()}');
      expect(
        find.descendant(
            of: find.byType(LyricsSheet),
            matching: find.text(station.songTitle)),
        findsOneWidget,
        reason: 'the song on top of its lyrics',
      );
      expect(app.audio.playbackState.value.playing, isTrue,
          reason: 'the station plays on under its lyrics');

      // A drag reads further down; the song doesn't scroll the lines back
      // while the listener reads.
      final before = shownLines();
      await app.tester.drag(
          find.byType(SyncedLyricsView), const Offset(0, -300));
      await app.pumpFor(const Duration(seconds: 1));
      final after = shownLines();
      expect(after.first, greaterThan(before.first),
          reason: 'the drag scrolled further down: $before, then $after');

      await app.tapTooltip('Închide');
      await app.waitFor(() => find.byType(LyricsSheet).evaluate().isEmpty,
          reason: 'the close button to close the lyrics');
      expect(lyricsChip(), findsOneWidget,
          reason: 'the full player again, its chip still there');
    });

    test('a song without lyrics has no "Versuri" chip', (app) async {
      final station = Stations.alpha;
      await app.expectPlaying(station, since: await app.tapStation(station));
      await app.openFullPlayer();
      expect(app.showsText(station.songTitle), isTrue,
          reason: 'the full player shows the song');
      await app.pumpFor(const Duration(seconds: 2));
      expect(find.byType(LyricsChip), findsNothing, reason: app.describe());
    });
  });

  // Every station shows in the same layout, so nothing moves: a station
  // without a song names itself in the song's place, and a radio, a TV
  // channel, a playlist's clip and a YouTube clip have their buttons in
  // the same places.
  group('Full player layout', () {
    Finder inFullPlayer(Finder finder) =>
        find.descendant(of: find.byType(FullAudioPlayer), matching: finder);
    Finder inMiniPlayer(Finder finder) =>
        find.descendant(of: find.byType(MiniAudioPlayer), matching: finder);

    /// The full player's [T] keyed `<prefix>…`, once its crossfade is over;
    /// null while the old one and the new one both show.
    Element? keyed<T extends Widget>(String prefix) {
      final found = inFullPlayer(find.byWidgetPredicate((widget) =>
          widget is T &&
          widget.key is ValueKey<String> &&
          (widget.key! as ValueKey<String>).value.startsWith(prefix)));
      final elements = found.evaluate();
      return elements.length == 1 ? elements.single : null;
    }

    Rect rectOf(Element element) {
      final box = element.renderObject! as RenderBox;
      return box.localToGlobal(Offset.zero) & box.size;
    }

    /// The full player's song line (a playlist's item), once settled.
    String? songLine() =>
        (keyed<ShrinkToFitText>('song-')?.widget as ShrinkToFitText?)?.text;

    /// Where the full player's song, the line under it, the transport and
    /// the actions are; [lastAction] is the label of the fourth action.
    Map<String, Rect> fullPlayerLayout(RadioApp app,
        {String lastAction = 'Istoric'}) {
      Rect at(Finder finder) => app.tester.getRect(finder);
      return {
        'song': rectOf(keyed<ShrinkToFitText>('song-')!),
        'line under the song': rectOf(keyed<Align>('artist-')!),
        'play': at(inFullPlayer(find.byType(AnimatedPlayButton))),
        'previous': at(inFullPlayer(find.byIcon(Icons.fast_rewind_rounded))),
        'next': at(inFullPlayer(find.byIcon(Icons.fast_forward_rounded))),
        'first action': at(inFullPlayer(find.text('Favorit'))),
        'last action': at(inFullPlayer(find.text(lastAction))),
      };
    }

    void expectSameLayout(
      Map<String, Rect> actual,
      Map<String, Rect> expected, {
      required String reason,
    }) {
      for (final MapEntry(:key, value: want) in expected.entries) {
        final got = actual[key]!;
        // The center, not the left edge: a label of another length centers
        // on the same point.
        for (final (edge, a, b) in [
          ('top', got.top, want.top),
          ('bottom', got.bottom, want.bottom),
          ('center', got.center.dx, want.center.dx),
        ]) {
          expect(a, closeTo(b, 0.5),
              reason: '$reason: the $key\'s $edge is at $a, not $b');
        }
      }
    }

    test(
        "a station without a song names itself in the song's place, and "
        'nothing moves when a song starts', (app) async {
      const station = Stations.gamma;
      final songWithArtist = '${station.songTitle} • ${station.songArtist}';
      server.catalog.dropSong(station);
      await app.expectPlaying(station, since: await app.tapStation(station));
      // The tap asks for what changed since the app's last ask, and not at
      // all when that ask is the one the test before made within the same
      // 10 s (the station switches): the listener pulls the list.
      await app.pullToRefresh();
      await app.waitFor(
          () => app.audio.currentStation.valueOrNull?.namesSong == false,
          reason: 'the API to leave out its song',
          timeout: const Duration(seconds: 30));

      final row = await app.showStation(station);
      expect(find.descendant(of: row, matching: find.text(station.title)),
          findsNWidgets(2),
          reason: "its row names it, then again in the song's place");
      await app.waitFor(
          () => inMiniPlayer(find.text(station.title)).evaluate().length == 2,
          reason: "the mini player names it in the song's line too");
      List<Rect> miniLines(String song) => [
            app.tester.getRect(inMiniPlayer(find.text(station.title)).first),
            app.tester.getRect(inMiniPlayer(find.text(song)).last),
          ];
      final miniWithoutSong = miniLines(station.title);
      final lockScreen = app.audio.mediaItem.value!;
      expect((lockScreen.title, lockScreen.artist, lockScreen.displaySubtitle),
          (station.title, station.title, station.title),
          reason: "the lock screen names it in the song's place");

      await app.openFullPlayer();
      await app.waitFor(() => songLine() == station.title,
          reason: "the full player names it in the song's place, "
              'not "${songLine()}"');
      final withoutSong = fullPlayerLayout(app);
      expect(withoutSong['line under the song']!.height, greaterThan(10),
          reason: "the artist's line keeps its room, empty");

      // The station names its song again; the app polls every minute, so
      // the listener pulls the list to see it now.
      await app.closeFullPlayer();
      server.catalog.restoreSong(station);
      await app.pullToRefresh();
      await app.waitFor(
          () => inMiniPlayer(find.text(songWithArtist)).evaluate().isNotEmpty,
          reason: 'the mini player to show the song');
      final miniWithSong = miniLines(songWithArtist);
      for (final (index, line) in ['name', 'song'].indexed) {
        expect(miniWithSong[index].top,
            closeTo(miniWithoutSong[index].top, 0.5),
            reason: "the mini player's $line line stays in place");
      }

      await app.openFullPlayer();
      await app.waitFor(() => songLine() == station.songTitle,
          reason: 'the full player to show the song');
      await app.pumpFor(const Duration(milliseconds: 500));
      expectSameLayout(fullPlayerLayout(app), withoutSong,
          reason: 'nothing moves in the full player when the song starts');
    });

    test(
        'a radio, a TV channel, a playlist clip and a YouTube clip have '
        'their buttons in the same places', (app) async {
      final playlist = GetIt.instance<PlaylistController>();
      final layouts = <FakeStation, Map<String, Rect>>{};
      for (final station in [
        Stations.alpha,
        Stations.tvOne,
        Stations.audioPlaylist,
        Stations.subtitlesVideo,
        Stations.youtubePlaylist,
      ]) {
        await app.tapStation(station);
        await app.waitFor(
            () =>
                app.audio.currentStation.valueOrNull?.slug == station.slug &&
                (!station.isPlaylist ||
                    playlist.currentItem.valueOrNull != null),
            reason: '${station.title} to start');
        await app.showFullPlayer();
        await app.waitFor(
            () => songLine() != null && keyed<Align>('artist-') != null,
            reason: '${station.title} in the full player');
        await app.pumpFor(const Duration(seconds: 2));
        layouts[station] = fullPlayerLayout(app,
            lastAction: station.isPlaylist ? 'Listă' : 'Istoric');
        if (station == Stations.audioPlaylist) {
          expect(inFullPlayer(find.byType(Slider)).hitTestable(),
              findsOneWidget,
              reason: "an audio clip's seek bar shows under its title");
        }
        await app.closeFullPlayer();
      }
      final radio = layouts[Stations.alpha]!;
      for (final MapEntry(key: station, value: layout) in layouts.entries) {
        expectSameLayout(layout, radio,
            reason: '${station.title} has the buttons where a radio has them');
      }
    });

    test('a playlist lists its items from "Listă", and a tap plays one',
        (app) async {
      const station = Stations.audioPlaylist;
      final playlist = GetIt.instance<PlaylistController>();
      await app.tapStation(station);
      await app.waitFor(
          () => playlist.currentItem.valueOrNull?.id == station.audioItemId,
          reason: 'the first clip to start');
      await app.showPlaylistItems();
      final sheet = find.byType(PlaylistItemsSheet);
      Finder inSheet(String text) =>
          find.descendant(of: sheet, matching: find.text(text)).hitTestable();
      expect(inSheet('Listă de redare'), findsOneWidget,
          reason: 'the sheet of the items');
      expect(inSheet('${station.title} sermon'), findsOneWidget,
          reason: 'the clip playing, in view');

      await app.tester.tap(inSheet('${station.title} second sermon'));
      await app.waitFor(
          () =>
              playlist.currentItem.valueOrNull?.id ==
                  station.secondAudioItemId &&
              sheet.evaluate().isEmpty,
          reason: 'a tap to play the second clip and close the sheet');
      await app.waitFor(
          () => songLine() == '${station.title} second sermon',
          reason: "the second clip in the song's place");
    });
  });

  group('Bad network', () {
    test('starts and keeps playing on a slow mobile network', (app) async {
      server.conditions.set(
        const Link(latency: Duration(milliseconds: 600), bytesPerSecond: 16000),
      );
      final tappedAt = await app.tapStation(Stations.alpha);
      await app.expectPlaying(Stations.alpha,
          since: tappedAt,
          within: const Duration(seconds: 30),
          listenFor: const Duration(seconds: 20));
    });

    test('keeps playing through a 20-second stall of the stream',
        (app) async {
      await app.expectPlaying(Stations.alpha,
          since: await app.tapStation(Stations.alpha));

      server.conditions.set(
        const Link(outage: Outage.silent),
        origins: [Origin.hls],
      );
      await app.expectAudioAdvances(const Duration(seconds: 20));
      server.conditions.restore();
      await app.expectAudioAdvances(const Duration(seconds: 10));
    });

    test('falls back to the MP3 stream when HLS is down', (app) async {
      server.conditions.set(
        const Link(outage: Outage.serverError),
        origins: [Origin.hls],
      );
      final tappedAt = await app.tapStation(Stations.alpha);
      await app.expectPlaying(Stations.alpha, since: tappedAt);
      expect(
        server.requests.any((r) =>
            r.origin == Origin.mp3 &&
            r.station == Stations.alpha.slug &&
            r.bytesSent > 0),
        isTrue,
        reason: 'the audio came from the MP3 stream',
      );
    });

    test('an MP3 fallback is turned down as the HLS it stands in for',
        (app) async {
      server.conditions.set(
        const Link(outage: Outage.serverError),
        origins: [Origin.hls],
      );
      await app.expectPlaying(Stations.alpha,
          since: await app.tapStation(Stations.alpha));
      expect(app.audio.loadedStreamType, isNot('HLS'),
          reason: 'the audio comes from the MP3 stream');
      expectStreamGain(app, Stations.alpha.audioGainDb);
    });

    test('a station with only an MP3 stream plays when it is slow to start',
        (app) async {
      // On iPhone, AVPlayer opens an MP3 stream in two or three requests,
      // one after the other: its load takes 8-12 s, longer than the 5 s a
      // load may take when another stream could take over (a 320 kb/s
      // stream on mobile data).
      server.conditions.set(
        const Link(latency: Duration(seconds: 4)),
        origins: [Origin.mp3],
      );
      final errors = <ConnectionError>[];
      final errorsShown = app.audio.connectionError.listen(errors.add);
      addTearDown(errorsShown.cancel);

      final tappedAt = await app.tapStation(Stations.gamma);
      await app.expectPlaying(Stations.gamma,
          since: tappedAt, within: const Duration(seconds: 30));
      expect(errors, isEmpty,
          reason: 'no connection error while the station was loading');
    });

    test('reconnects by itself after the connection drops', (app) async {
      await app.expectPlaying(Stations.gamma,
          since: await app.tapStation(Stations.gamma));

      server.conditions.set(
        const Link(outage: Outage.refused),
        origins: [Origin.mp3],
      );
      await app.pumpFor(const Duration(seconds: 8));
      final restoredAt = DateTime.now();
      server.conditions.restore();
      await app.expectPlaying(Stations.gamma,
          since: restoredAt, within: const Duration(seconds: 45));
    });

    test('resumes by itself when the internet comes back', (app) async {
      await app.expectPlaying(Stations.gamma,
          since: await app.tapStation(Stations.gamma));

      server.conditions.goOffline();
      await app.waitFor(() => app.network.isOffline.value,
          reason: 'the app to notice it is offline',
          timeout: const Duration(seconds: 30));
      final restoredAt = DateTime.now();
      server.conditions.restore();
      await app.expectPlaying(Stations.gamma,
          since: restoredAt, within: const Duration(seconds: 60));
    });

    test('a station tapped while offline plays once the internet is back',
        (app) async {
      server.conditions.goOffline();
      await app.tapStation(Stations.beta);
      await app.pumpFor(const Duration(seconds: 8));
      final restoredAt = DateTime.now();
      server.conditions.restore();
      await app.expectPlaying(Stations.beta,
          since: restoredAt, within: const Duration(seconds: 60));
    });

    test('keeps playing while the API is down', (app) async {
      await app.expectPlaying(Stations.alpha,
          since: await app.tapStation(Stations.alpha));

      server.conditions.set(
        const Link(outage: Outage.serverError),
        origins: [Origin.api, Origin.images],
      );
      await app.expectAudioAdvances(const Duration(seconds: 30));
    });
  });

  group('Maintenance', () {
    /// Prints [timing], each request it made, and returns it.
    StartTiming report(StartTiming timing) {
      debugPrint(timing.summary);
      timing.trace.forEach(debugPrint);
      return timing;
    }

    test('a station whose HLS answers the maintenance page plays its MP3 '
        'stream at once', (app) async {
      // A station playing first, as when the listener switches.
      await app.expectPlaying(Stations.gamma,
          since: await app.tapStation(Stations.gamma));
      server.conditions.set(
        const Link(outage: Outage.maintenance),
        origins: [Origin.hls],
      );
      final tappedAt = await app.tapStation(Stations.alpha);
      final timing = report(await app.timeStart(
          'HLS in maintenance', Stations.alpha,
          since: tappedAt));
      expect(app.audio.loadedStreamType, isNot('HLS'),
          reason: 'the audio comes from the MP3 stream');
      expect(
        timing.requests.where((r) => r.path.endsWith('/index.m3u8')).length,
        1,
        reason: 'index.m3u8 is asked for by the app alone: a refused start '
            'variant is not loaded again from it',
      );
      expect(timing.playing, lessThan(const Duration(seconds: 2)),
          reason: 'no retry or timer waits on a playlist the origin '
              'answered with its maintenance page');
    });

    final notice = find.byType(MaintenanceNoticeCard);
    final thumbsUp = find
        .byWidgetPredicate((widget) =>
            widget is Semantics && widget.properties.label == 'Îmi place')
        .hitTestable();

    /// Puts the API and the HLS origin behind the maintenance page, and
    /// waits for the notice: the app's next API request (a pull to
    /// refresh) meets the page.
    Future<void> enterMaintenance(RadioApp app) async {
      server.conditions.set(
        const Link(outage: Outage.maintenance),
        origins: [Origin.api, Origin.hls],
      );
      await app.pullToRefresh();
      await app.waitFor(() => app.showsText(MaintenanceCopy.title),
          reason: 'the maintenance notice to show',
          timeout: const Duration(seconds: 20));
    }

    test('while the API is in maintenance a notice shows, a station starts '
        'on its own server at once, and its song and reviews are hidden',
        (app) async {
      await app.showStation(Stations.alpha);
      expect(find.textContaining(Stations.alpha.songTitle), findsWidgets,
          reason: 'the song shows before the maintenance');

      await enterMaintenance(app);
      expect(app.showsText(MaintenanceCopy.body), isTrue,
          reason: 'the notice says the stations normally keep playing');
      expect(app.showsText(FakeRadioServer.maintenanceMessageRo), isFalse,
          reason: "the app's own words, not the page's (\"posturile vor "
              'reveni"), as the stations play');
      expect(find.textContaining(Stations.alpha.songTitle), findsNothing,
          reason: 'no song from the API while it is in maintenance');

      final tappedAt = await app.tapStation(Stations.alpha);
      final timing = report(await app.timeStart(
          'API in maintenance', Stations.alpha,
          since: tappedAt));
      expect(
        server.requests
            .where((r) => r.origin == Origin.hls && !r.at.isBefore(tappedAt)),
        isEmpty,
        reason: 'no HLS while the API, and the origin with it, is in '
            'maintenance',
      );
      expect(timing.playing, lessThan(const Duration(seconds: 2)));

      await app.openFullPlayer();
      expect(find.textContaining(Stations.alpha.songTitle), findsNothing,
          reason: 'the player shows the station, not an old song');
      expect(app.showsText('Istoric'), isFalse, reason: 'no song history');
      expect(app.showsText('Recenzii'), isFalse, reason: 'no reviews');
      expect(thumbsUp, findsNothing, reason: 'no song to rate');
      await app.closeFullPlayer();
    });

    test('a review the API refuses with its maintenance 405 closes the sheet '
        'and turns maintenance on, not an error', (app) async {
      // Not Alpha: the Reviews tests like its song, and a second like
      // would take the first one back instead of opening the sheet.
      await app.expectPlaying(Stations.delta,
          since: await app.tapStation(Stations.delta));
      await app.openFullPlayer();
      await app.tapSemanticsLabel('Îmi place');
      await app.waitFor(() => app.showsText('Trimite recenzia'),
          reason: 'the review sheet to open');

      server.conditions.set(
        const Link(outage: Outage.maintenance),
        origins: [Origin.api],
      );
      final sentAt = DateTime.now();
      await app.tapText('Trimite recenzia');
      await app.waitFor(() => !app.showsText('Trimite recenzia'),
          reason: 'the sheet to close: there is nothing to correct',
          timeout: const Duration(seconds: 10));
      expect(
        server.requests.any((r) =>
            r.method == 'POST' &&
            r.path == '/api/v1/reviews/' &&
            !r.at.isBefore(sentAt)),
        isTrue,
        reason: 'the review was sent, and answered 405',
      );
      expect(ApiMaintenance.instance.isActive, isTrue,
          reason: "the 405's X-Maintenance says maintenance");
      expect(app.showsText('Recenzii'), isFalse,
          reason: 'the reviews hide from the player');
      expect(thumbsUp, findsNothing, reason: 'no song to rate');
      await app.closeFullPlayer();
      expect(notice.hitTestable(), findsOneWidget,
          reason: 'the notice shows on Home');
    });

    test('the first normal answer ends the maintenance by itself: the songs '
        'come back, and the next station plays HLS again', (app) async {
      await enterMaintenance(app);
      final tappedAt = await app.tapStation(Stations.alpha);
      await app.expectPlayingFrom(Stations.alpha, Origin.mp3, since: tappedAt);

      server.conditions.restore();
      // No pull to refresh: the app asks again by itself, every minute.
      await app.waitFor(() => notice.evaluate().isEmpty,
          reason: 'the notice to go at the next normal answer',
          timeout: const Duration(seconds: 75));
      await app.waitFor(
          () => find
              .textContaining(Stations.alpha.songTitle)
              .evaluate()
              .isNotEmpty,
          reason: 'the songs to come back',
          timeout: const Duration(seconds: 10));
      expect(app.audio.loadedStreamType, isNot('HLS'),
          reason: 'the station playing keeps its stream');

      final switchedAt = await app.tapStation(Stations.beta);
      await app.expectPlayingFrom(Stations.beta, Origin.hls,
          since: switchedAt);
    }, timeout: const Timeout(Duration(minutes: 4)));

    test('the notice, once closed, stays closed for the rest of the '
        'maintenance and comes back with the next one', (app) async {
      await enterMaintenance(app);
      await app.tapKey('maintenance-close');
      await app.waitFor(() => notice.evaluate().isEmpty,
          reason: 'the notice to close');
      await app.pullToRefresh();
      expect(notice, findsNothing,
          reason: 'still closed while the maintenance goes on');

      server.conditions.restore();
      await app.pullToRefresh();
      await app.waitFor(() => !ApiMaintenance.instance.isActive,
          reason: 'the maintenance to end at the normal answer');
      await enterMaintenance(app);
      expect(notice.hitTestable(), findsOneWidget,
          reason: 'a new maintenance shows the notice again');
    });

    test('a station playing HLS when the maintenance starts keeps playing',
        (app) async {
      await app.expectPlayingFrom(Stations.alpha, Origin.hls,
          since: await app.tapStation(Stations.alpha));
      await enterMaintenance(app);
      // Its forward buffer, then its MP3 stream once the playlist fails.
      await app.expectAudioAdvances(const Duration(seconds: 40));
    });

    test('an API that fails with a bare 503 is an outage, not maintenance',
        (app) async {
      server.conditions.set(
        const Link(outage: Outage.serverError),
        origins: [Origin.api],
      );
      await app.pullToRefresh();
      expect(notice, findsNothing, reason: 'no maintenance page answered');
      expect(ApiMaintenance.instance.isActive, isFalse);
      final tappedAt = await app.tapStation(Stations.beta);
      await app.expectPlayingFrom(Stations.beta, Origin.hls, since: tappedAt);
    });
  });

  group('Announcements', () {
    /// Runs [body] from a device that never saw an announcement, and
    /// leaves none behind for the tests after it.
    void announcementTest(
      String description,
      Future<void> Function(RadioApp app) body,
    ) =>
        test(description, (app) async {
          await _forgetAnnouncements(app);
          try {
            await body(app);
          } finally {
            server.announcements.clear();
            await _forgetAnnouncements(app);
          }
        });

    /// Serves the two home fixtures and pulls Home to refresh, which shows
    /// new announcements at once.
    Future<void> showAnnouncements(RadioApp app) async {
      server.announcements
        ..add(AnnouncementFixtures.verse())
        ..add(AnnouncementFixtures.concert());
      await app.pullToRefresh();
      await app.waitFor(() => app.showsText(AnnouncementFixtures.verseTitle),
          reason: 'the announcement card to show');
    }

    announcementTest(
        'a first launch has the card in its first home frame, with the '
        'stations', (app) async {
      // A healthy API, even when this test is the run's first, slow one.
      server.conditions.restore();
      server.announcements.add(AnnouncementFixtures.verse());
      // No list kept on the device: the launch asks the API.
      await app.coldStartAnnouncements();
      expect(app.cardInFirstHomeFrame, isTrue,
          reason: 'the card is there from the first frame; ${app.describe()}');
      expect(app.showsText(AnnouncementFixtures.verseTitle), isTrue);
    });

    announcementTest('a cold start has the kept card in its first home frame',
        (app) async {
      server.announcements.add(AnnouncementFixtures.verse());
      await app.coldStartAnnouncements();
      // The API is down at the next launch: the card can only come from
      // the list the device kept.
      server.conditions.set(
        const Link(outage: Outage.serverError),
        origins: [Origin.api],
      );
      await app.coldStartAnnouncements();
      expect(app.cardInFirstHomeFrame, isTrue,
          reason: 'the kept list shows in the first frame; ${app.describe()}');
      expect(app.showsText(AnnouncementFixtures.verseTitle), isTrue);
    });

    announcementTest(
        'with ANNOUNCEMENTS_ALWAYS_SHOW a closed announcement shows again at '
        'the next launch; without it, it stays closed', (app) async {
      server.announcements.add(AnnouncementFixtures.verse());
      Future<bool> closeAndRelaunch({required bool alwaysShow}) async {
        await app.coldStartAnnouncements(alwaysShow: alwaysShow);
        await app.waitFor(
            () => app.showsText(AnnouncementFixtures.verseTitle),
            reason: 'the card');
        await app.tapDismiss();
        await app.waitFor(() => RadioApp.announcementCard.evaluate().isEmpty,
            reason: 'the card to close');
        await app.coldStartAnnouncements(alwaysShow: alwaysShow);
        await app.pumpFor(const Duration(seconds: 2));
        return app.showsText(AnnouncementFixtures.verseTitle);
      }

      expect(await closeAndRelaunch(alwaysShow: true), isTrue,
          reason: 'a test build shows it again');
      expect(await closeAndRelaunch(alwaysShow: false), isFalse,
          reason: 'a store build keeps it closed');
    });

    announcementTest(
        'with ANNOUNCEMENTS_ALWAYS_SHOW, hide_after_seconds and '
        'max_impressions do not take the card away', (app) async {
      server.announcements.add({
        ...AnnouncementFixtures.verse(),
        'hide_after_seconds': 2,
        'max_impressions': 1,
      });
      for (final launch in [1, 2]) {
        await app.coldStartAnnouncements(alwaysShow: true);
        await app.waitFor(
            () => app.showsText(AnnouncementFixtures.verseTitle),
            reason: 'the card at launch $launch');
        await app.pumpFor(const Duration(seconds: 4));
        expect(app.showsText(AnnouncementFixtures.verseTitle), isTrue,
            reason: 'still on screen past its 2 s at launch $launch');
      }
      await app.coldStartAnnouncements();
      await app.pumpFor(const Duration(seconds: 2));
      expect(app.showsText(AnnouncementFixtures.verseTitle), isFalse,
          reason: 'a store build stops at its one impression');
    });

    announcementTest(
        'a list slower than the stations still shows in the same launch',
        (app) async {
      server
        ..announcements.add(AnnouncementFixtures.verse())
        ..announcementListDelay = const Duration(seconds: 3);
      await app.coldStartAnnouncements();
      expect(app.cardInFirstHomeFrame, isFalse,
          reason: 'the stations did not wait for a slow list');
      await app.waitFor(() => app.showsText(AnnouncementFixtures.verseTitle),
          reason: 'the card to grow in when the list arrives');
    });

    announcementTest(
        'a pull-to-refresh during a slow fetch gets the list as it is after '
        'the pull', (app) async {
      // A healthy API, even when this test is the run's first, slow one.
      server.conditions.restore();
      server.announcementListDelay = const Duration(seconds: 12);
      // Its fetch is still on the way: the launch waited 1.5 s, the list
      // it asked for is empty.
      await app.coldStartAnnouncements();
      server
        ..announcements.add(AnnouncementFixtures.verse())
        ..announcementListDelay = Duration.zero;
      await app.pullToRefresh();
      await app.waitFor(() => app.showsText(AnnouncementFixtures.verseTitle),
          reason: 'the list as it is after the pull');
    });

    announcementTest(
        'a refresh keeps the announcement on screen where it is', (app) async {
      await showAnnouncements(app);
      await app.swipeAnnouncement();
      await app.waitFor(() => app.showsText(AnnouncementFixtures.concertTitle),
          reason: 'the second announcement');
      server.announcements.insert(0, AnnouncementFixtures.newest());
      await app.pullToRefresh();
      await app.waitFor(() => app.showsPosition('3 din 3'),
          reason: 'the new announcement counted; ${app.describe()}');
      expect(app.showsText(AnnouncementFixtures.concertTitle), isTrue,
          reason: 'the card still shows the announcement it showed');
    });

    announcementTest(
        'max_per_load counts only the announcements meant for this phone',
        (app) async {
      server.announcementSettings = const {
        'rotation_mode': 'fixed',
        'max_per_load': 1,
      };
      server.announcements
        ..add(AnnouncementFixtures.webOnly())
        ..add(AnnouncementFixtures.verse())
        ..add(AnnouncementFixtures.concert());
      await app.pullToRefresh();
      await app.waitFor(() => app.showsText(AnnouncementFixtures.verseTitle),
          reason: 'the first announcement meant for a phone');
      expect(app.showsText(AnnouncementFixtures.webOnlyTitle), isFalse,
          reason: 'a website-only announcement never shows in the app');
      expect(app.showsPosition('1 din 2'), isFalse,
          reason: 'one announcement at most, so no count and no dots');
    });

    announcementTest(
        'the buttons sit under the text and span the card from the icon\'s '
        'left edge, on one row while they can; an old second button is '
        'ignored',
        (app) async {
      final tester = app.tester;
      Rect rectOf(Finder finder) => tester.getRect(finder.hitTestable().first);
      final dismissKey = find.byKey(const ValueKey('announcement-dismiss'));
      Rect buttonOf(String label) => rectOf(
          find.ancestor(of: find.text(label), matching: find.byType(InkWell)));

      // A short label: the button takes the row "Ascunde" leaves.
      server.announcements.add(AnnouncementFixtures.whatsappLive());
      await app.pullToRefresh();
      await app.waitFor(() => app.showsText(AnnouncementFixtures.whatsappJoin),
          reason: 'the WhatsApp card');
      final title = rectOf(find.text('Versetul Zilei'));
      var button = buttonOf(AnnouncementFixtures.whatsappJoin);
      var dismiss = rectOf(dismissKey);
      final tile = rectOf(find.byKey(const ValueKey('announcement-icon-tile')));
      final card = tester.getRect(find
          .descendant(
              of: RadioApp.announcementCard, matching: find.byType(DecoratedBox))
          .first);
      final contentRight =
          card.right - StationTileMetrics.contentPadding.right;
      expect(dismiss.right, closeTo(contentRight, 1),
          reason: 'the buttons end on the card\'s right padding');
      expect(title.left, greaterThan(tile.right),
          reason: 'the title beside the icon');
      expect(button.top, greaterThan(title.bottom),
          reason: 'the buttons sit under the text');
      expect(button.left, closeTo(tile.left, 1),
          reason: 'the button starts under the icon: no empty corner');
      expect((dismiss.center.dy - button.center.dy).abs(), lessThan(2),
          reason: '"Ascunde" on the button\'s row');
      expect(dismiss.left - button.right, closeTo(8, 1),
          reason: '"Ascunde" right after the button');

      // A label too long for one line beside "Ascunde": the row wraps.
      await app.tapDismiss();
      server.announcements.add(AnnouncementFixtures.longButtons(
          label: AnnouncementFixtures.wrappingPrimary));
      await app.pullToRefresh();
      await app.waitFor(
          () => app.showsText(AnnouncementFixtures.wrappingPrimary),
          reason: 'the card with long buttons');
      button = buttonOf(AnnouncementFixtures.wrappingPrimary);
      dismiss = rectOf(dismissKey);
      expect(dismiss.top, greaterThanOrEqualTo(button.bottom),
          reason: '"Ascunde" under a button that needs the row');
      for (final line in [button, dismiss]) {
        expect(line.left, closeTo(tile.left, 1),
            reason: 'each line spans the card');
        expect(line.right, closeTo(contentRight, 1),
            reason: 'each line spans the card');
      }
      expect(app.showsText(AnnouncementFixtures.legacySecondary), isFalse,
          reason: 'a second button from an older list is not drawn');
    });

    announcementTest(
        'on the station sheet and the push banner the icon tile spans exactly '
        'the tag and the title, for a one-line and a two-line title',
        (app) async {
      final service = GetIt.instance<AnnouncementsService>();
      final items = [
        Announcement.fromJson(AnnouncementFixtures.sized('small'))!,
        Announcement.fromJson(AnnouncementFixtures.sized('small',
            title: AnnouncementFixtures.twoLineTitle))!,
      ];
      await app.tester.pumpWidget(MaterialApp(
        theme: darkTheme,
        home: Scaffold(
          body: SafeArea(
            // As wide as the iPhone 17 the titles were written for, on any
            // screen.
            child: OverflowBox(
              alignment: Alignment.topLeft,
              minWidth: 402,
              maxWidth: 402,
              child: Column(children: [
                for (final (index, item) in items.indexed)
                  Container(
                    key: ValueKey('header-$index'),
                    padding: const EdgeInsets.all(StationsList.cardSideInset),
                    child: AnnouncementStaticCard(item: item, service: service),
                  ),
              ]),
            ),
          ),
        ),
      ));
      await app.pumpFor(const Duration(seconds: 1));
      final tester = app.tester;
      for (final (index, lines) in [(0, 1), (1, 2)]) {
        Rect inFrame(Finder finder) => tester.getRect(find.descendant(
            of: find.byKey(ValueKey('header-$index')), matching: finder));
        final tile = inFrame(find.byKey(const ValueKey('announcement-icon-tile')));
        // The label, not its pill: what the eye lines up.
        final tag = inFrame(find.text('Comunitate'));
        final title = inFrame(find.byKey(const ValueKey('announcement-title')));
        final where = 'a $lines-line title';
        expect(title.height, closeTo(lines * 16 * 1.3, 2),
            reason: '$where takes $lines line(s)');
        expect(tile.top, closeTo(tag.top, 1), reason: 'icon top, $where');
        expect(tag.left, closeTo(title.left, 1),
            reason: 'the label on the title\'s left edge, $where');
        expect(tile.bottom, closeTo(title.bottom, 1),
            reason: 'icon bottom on the title\'s, $where');
        expect(tile.width, tile.height, reason: 'a square tile, $where');
      }
    });

    announcementTest(
        'the home card reads as a station tile: the logo\'s size and place, '
        'the station title, a hue line, the pager where the listeners are, '
        'its arrows only',
        (app) async {
      server.announcements
        ..add(AnnouncementFixtures.whatsappLive())
        ..add(AnnouncementFixtures.sized('large'));
      await app.pullToRefresh();
      await app.waitFor(() => app.showsPosition('1 din 2'), reason: 'the card');
      await app.pumpFor(const Duration(seconds: 1));
      final tester = app.tester;
      Rect visible(Finder finder) =>
          tester.getRect(finder.hitTestable().first);

      // A station tile under it.
      final row = find.byKey(const ValueKey('station-e2e-alpha'));
      final logo =
          tester.getRect(find.descendant(of: row, matching: find.byType(ClipRRect)).first);
      final stationTitle = find.descendant(of: row, matching: find.text('E2E Alpha'));
      final stationStyle = tester.widget<Text>(stationTitle).style;

      // The cards as drawn, without the space around them.
      final card = tester.getRect(find
          .descendant(
              of: RadioApp.announcementCard, matching: find.byType(DecoratedBox))
          .first);
      final stationCard = tester.getRect(find
          .descendant(of: row, matching: find.byType(DecoratedBox))
          .first);
      final tile = visible(find.byKey(const ValueKey('announcement-icon-tile')));
      final titleFinder = find.byKey(const ValueKey('announcement-title'));
      final title = visible(titleFinder);
      final line = visible(find.byKey(const ValueKey('announcement-category-line')));
      final next = visible(find.byKey(const ValueKey('announcement-next')));
      expect(tile.size, logo.size, reason: 'the icon tile as big as a logo');
      expect(tile.left, closeTo(logo.left, 1),
          reason: 'where a logo sits in its card');
      expect(tile.top - card.top, closeTo(logo.top - stationCard.top, 1),
          reason: 'a logo\'s inset from its card\'s top');
      expect(title.left, closeTo(tester.getRect(stationTitle).left, 1),
          reason: 'the title where a station\'s is');
      final style = tester.widget<Text>(titleFinder.hitTestable().first).style;
      expect(style?.fontSize, stationStyle?.fontSize,
          reason: 'the station-title size');
      expect(style?.fontWeight, stationStyle?.fontWeight,
          reason: 'the station-title weight');
      expect(line.top, greaterThanOrEqualTo(title.bottom),
          reason: 'the category line under the title');
      // The pager mirrors the station tile's heart: as far from the top-right
      // corner as the heart is from the bottom-right one.
      final heart = tester.getRect(find
          .descendant(of: row, matching: find.byIcon(Icons.favorite_border_sharp))
          .first);
      final circle = visible(find.descendant(
          of: find.byKey(const ValueKey('announcement-next')),
          matching: find.byKey(const ValueKey('announcement-pager-circle'))));
      expect(card.right - circle.right,
          closeTo(stationCard.right - heart.right, 1),
          reason: 'the pager as far from the right as the heart');
      expect(circle.top - card.top,
          closeTo(stationCard.bottom - heart.bottom, 1),
          reason: 'the pager as far from the top as the heart from the bottom');
      expect(next.right, lessThanOrEqualTo(card.right));
      // Only the arrows in the corner, no "i din n": the title gets the room.
      expect(
          find.descendant(
              of: RadioApp.announcementCard,
              matching: find.textContaining(RegExp(r'^\d+ din \d+$'))),
          findsNothing,
          reason: 'no "i din n" on the card');
      final previous =
          visible(find.byKey(const ValueKey('announcement-previous')));
      expect(next.left, closeTo(previous.right, 1),
          reason: 'the arrows side by side, nothing between them');
      final titleRoom = (tester.renderObject(titleFinder.hitTestable().first)
              as RenderBox)
          .constraints
          .maxWidth;
      expect(title.left + titleRoom, closeTo(previous.left, 1),
          reason: 'the title runs up to the arrows');

      // The admin's size does not change the home card's tile.
      await app.tapKey('announcement-next');
      await app.waitFor(() => app.showsPosition('2 din 2'), reason: 'the second');
      await app.pumpFor(const Duration(milliseconds: 600));
      expect(visible(find.byKey(const ValueKey('announcement-icon-tile'))).size,
          logo.size,
          reason: 'a large icon still takes the logo size on the home card');
    });

    announcementTest(
        'the button takes the admin\'s color or the app\'s, and the category '
        'line the announcement\'s hue, or stays grey', (app) async {
      server.announcements
        ..add(AnnouncementFixtures.verse())
        ..add(AnnouncementFixtures.uncolored());
      await app.pullToRefresh();
      await app.waitFor(() => app.showsText(AnnouncementFixtures.verseTitle),
          reason: 'the card');
      Color fillOf(String text, Type type) {
        final box = find
            .ancestor(
                of: find.text(text).hitTestable(),
                matching: find.byType(type))
            .first;
        final widget = app.tester.widget(box);
        return switch (widget) {
          Material(:final color?) => color,
          Container(decoration: BoxDecoration(:final color?)) => color,
          _ => throw StateError('no fill on $text'),
        };
      }

      Color textColorOf(String text) => app.tester
          .widget<Text>(find.text(text).hitTestable().first)
          .style!
          .color!;
      final theme =
          Theme.of(app.tester.element(find.text('Community').first));

      expect(fillOf('Join the group', Material), const Color(0xFF0F6E63),
          reason: "the admin's button color stays");
      expect(textColorOf('Community'),
          theme.announcementCategoryLine(
              Announcement.fromJson(AnnouncementFixtures.verse())!),
          reason: "the category line in the announcement's hue");

      await app.tapKey('announcement-next');
      await app.waitFor(
          () => app.showsText(AnnouncementFixtures.uncoloredTitle),
          reason: 'the card without colors');
      expect(fillOf(AnnouncementFixtures.uncoloredButton, Material),
          AppColors.announcementButton,
          reason: "the button takes the app's pink");
      expect(textColorOf(AnnouncementFixtures.uncoloredCategory),
          theme.announcementColors.muted,
          reason: 'without a color the category line stays grey');
    });

    announcementTest(
        'a push while the app is open slides down a card as tall as its '
        'content', (app) async {
      // What a push in the foreground does once it has the announcement
      // (FCM can't reach the simulator).
      AnnouncementBanner.show(
        Announcement.fromJson(AnnouncementFixtures.concert())!,
        GetIt.instance<AnnouncementsService>(),
      );
      final card = find.byKey(const ValueKey(
          'announcement-static-${AnnouncementFixtures.concertSlug}'));
      await app.waitFor(() => card.hitTestable().evaluate().isNotEmpty,
          reason: 'the banner to slide down');
      final height = app.tester.getSize(card).height;
      expect(height, lessThan(260),
          reason: 'the banner is as tall as its card, not the screen');
      await app.tapDismiss();
      await app.waitFor(() => card.evaluate().isEmpty,
          reason: 'the banner to go after "Ascunde"');
    });

    announcementTest(
        'a title-only announcement leaves no gap for its empty body in the '
        'card, the push banner and the page', (app) async {
      server.announcements.add(AnnouncementFixtures.titleOnly());
      await app.pullToRefresh();
      await app.waitFor(
          () => app.showsText(AnnouncementFixtures.titleOnlyTitle),
          reason: 'the card');
      final card = RadioApp.announcementCard;
      expect(
          find.descendant(of: card, matching: find.byType(InlineMarkdownText)),
          findsNothing,
          reason: 'no body line');
      // The card also lays out an invisible copy of the slide; the last
      // one is the slide on screen.
      final titleBottom = app.tester
          .getBottomLeft(find.text(AnnouncementFixtures.titleOnlyTitle).last)
          .dy;
      final buttonTop = app.tester
          .getTopLeft(find.text(AnnouncementFixtures.titleOnlyButton).last)
          .dy;
      final tileBottom = app.tester
          .getRect(find
              .byKey(const ValueKey('announcement-icon-tile'))
              .hitTestable()
              .first)
          .bottom;
      expect(buttonTop - max(titleBottom, tileBottom), lessThan(24),
          reason: 'the button sits right under the logo and title');

      // The push banner shows the same slide.
      AnnouncementBanner.show(
        Announcement.fromJson(AnnouncementFixtures.titleOnly())!,
        GetIt.instance<AnnouncementsService>(),
      );
      final banner = find.byKey(const ValueKey(
          'announcement-static-${AnnouncementFixtures.titleOnlySlug}'));
      await app.waitFor(() => banner.hitTestable().evaluate().isNotEmpty,
          reason: 'the banner to slide down');
      expect(
          find.descendant(
              of: banner, matching: find.byType(InlineMarkdownText)),
          findsNothing,
          reason: 'no body line in the banner');
      AnnouncementBanner.hide();
      await app.pumpFor(const Duration(milliseconds: 500));

      await app.tapText(AnnouncementFixtures.titleOnlyButton);
      await app.waitFor(
          () => find.byKey(const ValueKey('markdown')).evaluate().isNotEmpty,
          reason: 'the page, loaded');
      expect(find.byType(MarkdownBody), findsNothing,
          reason: 'the page has no empty text block');
    });

    announcementTest(
        'button labels keep to one line, both buttons are one height and the '
        'row spans the card; "Ascunde" goes under the main button, both full '
        'width, only when they don\'t fit side by side', (app) async {
      final items = [
        Announcement.fromJson(AnnouncementFixtures.whatsappVerse())!,
        Announcement.fromJson(AnnouncementFixtures.longButtons())!,
        Announcement.fromJson(AnnouncementFixtures.poll())!,
        Announcement.fromJson(AnnouncementFixtures.whatsappLive())!,
        // A text-link button keeps its own width.
        Announcement.fromJson(AnnouncementFixtures.concert())!,
      ];
      final service = GetIt.instance<AnnouncementsService>();
      final tester = app.tester;
      for (final width in [375.0, 402.0]) {
        for (final scale in [1.0, 1.3]) {
          await tester.pumpWidget(MaterialApp(
            theme: darkTheme,
            home: Scaffold(
              body: Builder(
                builder: (context) => MediaQuery(
                  data: MediaQuery.of(context)
                      .copyWith(textScaler: TextScaler.linear(scale)),
                  child: SingleChildScrollView(
                    child: Column(children: [
                      for (final (index, item) in items.indexed)
                        SizedBox(
                          key: ValueKey('buttons-$index'),
                          width: width,
                          child: AnnouncementCard(
                            items: [item],
                            service: service,
                            margin: const EdgeInsets.all(
                                StationsList.cardSideInset),
                          ),
                        ),
                    ]),
                  ),
                ),
              ),
            ),
          ));
          await app.pumpFor(const Duration(milliseconds: 600));
          for (final (index, item) in items.indexed) {
            final frame = find.byKey(ValueKey('buttons-$index'));
            Finder inFrame(Finder finder) =>
                find.descendant(of: frame, matching: finder).last;
            final where = '"${item.button!.label}", ${width.toInt()} px, '
                'text ${scale}x';
            final labelFinder = inFrame(find.text(item.button!.label));
            final label = tester.renderObject<RenderParagraph>(labelFinder);
            final lines = label
                .getBoxesForSelection(TextSelection(
                    baseOffset: 0, extentOffset: item.button!.label.length))
                .map((box) => box.top.round())
                .toSet();
            expect(lines.length, 1, reason: 'one line, $where');
            final button = tester.getRect(find
                .ancestor(of: labelFinder, matching: find.byType(InkWell))
                .first);
            final dismiss = tester.getRect(
                inFrame(find.byKey(const ValueKey('announcement-dismiss'))));
            expect(button.height, closeTo(dismiss.height, 0.5),
                reason: 'one height, $where');
            // The card's content ends at its right padding, as a station
            // tile's heart does.
            final contentLeft = tester.getRect(frame).left +
                StationsList.cardSideInset +
                StationTileMetrics.contentPadding.left;
            final contentRight = tester.getRect(frame).right -
                StationsList.cardSideInset -
                StationTileMetrics.contentPadding.right;
            expect(dismiss.right, closeTo(contentRight, 1),
                reason: '"Ascunde" on the right, $where');
            expect(button.left, closeTo(contentLeft, 1),
                reason: 'the main button from the left edge, $where');
            final isLink =
                item.button!.style == AnnouncementButtonStyle.text;
            final sideBySide = (button.center.dy - dismiss.center.dy).abs() < 1;
            if (sideBySide) {
              if (isLink) {
                expect(button.right, lessThanOrEqualTo(dismiss.left - 8),
                    reason: 'a link before "Ascunde", $where');
              } else {
                expect(dismiss.left - button.right, closeTo(8, 1),
                    reason: 'the main button fills up to "Ascunde", $where');
              }
            } else {
              expect(dismiss.top, greaterThanOrEqualTo(button.bottom),
                  reason: '"Ascunde" under the main button, $where');
              for (final line in [button, dismiss]) {
                expect(line.left, closeTo(contentLeft, 1),
                    reason: 'each line full width, $where');
                expect(line.right, closeTo(contentRight, 1),
                    reason: 'each line full width, $where');
              }
            }
            expect(label.didExceedMaxLines, isFalse,
                reason: 'the whole label shows, $where');
          }
          expect(tester.takeException(), isNull, reason: 'no overflow');
        }
      }
    });

    announcementTest(
        'the home card title wraps to three lines clear of the arrows, then '
        'ends in "…"', (app) async {
      final long = Announcement.fromJson(
          AnnouncementFixtures.sized('small',
              title: AnnouncementFixtures.twoLineTitle))!;
      final tooLong =
          Announcement.fromJson(AnnouncementFixtures.tooLongTitle())!;
      final other = Announcement.fromJson(AnnouncementFixtures.whatsappLive())!;
      final service = GetIt.instance<AnnouncementsService>();
      final tester = app.tester;
      for (final width in [375.0, 402.0]) {
        for (final scale in [1.0, 1.3]) {
          await tester.pumpWidget(MaterialApp(
            theme: darkTheme,
            home: Scaffold(
              body: Builder(
                builder: (context) => MediaQuery(
                  data: MediaQuery.of(context).copyWith(
                      size: Size(width, MediaQuery.of(context).size.height),
                      textScaler: TextScaler.linear(scale)),
                  child: SingleChildScrollView(
                    child: Column(children: [
                      for (final (index, item) in [long, tooLong].indexed)
                        SizedBox(
                          key: ValueKey('title-$index'),
                          width: width,
                          // Two announcements, so the arrows show.
                          child: AnnouncementCard(
                            items: [item, other],
                            service: service,
                            margin: const EdgeInsets.all(
                                StationsList.cardSideInset),
                          ),
                        ),
                    ]),
                  ),
                ),
              ),
            ),
          ));
          await app.pumpFor(const Duration(milliseconds: 600));
          for (final (index, item) in [long, tooLong].indexed) {
            final frame = find.byKey(ValueKey('title-$index'));
            Finder inFrame(String key) => find
                .descendant(of: frame, matching: find.byKey(ValueKey(key)))
                .hitTestable()
                .first;
            final where = '"${item.title}", ${width.toInt()} px, '
                'text ${scale}x';
            final titleFinder = inFrame('announcement-title');
            final title = tester.renderObject<RenderParagraph>(titleFinder);
            final lines = title
                .getBoxesForSelection(TextSelection(
                    baseOffset: 0, extentOffset: item.title.length))
                .map((box) => box.top.round())
                .toSet()
                .length;
            final previous = tester.getRect(inFrame('announcement-previous'));
            expect(
                tester.getTopLeft(titleFinder).dx + title.constraints.maxWidth,
                lessThanOrEqualTo(previous.left + 1),
                reason: 'every title line clear of the arrows, $where');
            expect(lines, lessThanOrEqualTo(StationTileMetrics.titleLines),
                reason: 'three lines at most, $where');
            if (item == tooLong || title.didExceedMaxLines) {
              expect(title.didExceedMaxLines, isTrue,
                  reason: 'cut short, $where');
              expect(lines, StationTileMetrics.titleLines,
                  reason: 'cut only after the third line, $where');
              expect(title.overflow, TextOverflow.ellipsis,
                  reason: 'ends in "…", $where');
            }
            if (item == long && scale == 1.0) {
              expect(title.didExceedMaxLines, isFalse,
                  reason: 'the whole title in three lines, $where');
            }
          }
          expect(tester.takeException(), isNull, reason: 'no overflow');
        }
      }
    });

    announcementTest(
        "the icon tile and the tag take the announcement's hue, readable at "
        'AA in both themes', (app) async {
      // Hue: the button's color, else the category's, else none.
      final themes = {'light': lightTheme, 'dark': darkTheme};
      for (final MapEntry(key: name, value: theme) in themes.entries) {
        for (final hex in ['#0D8040', '#075E54', '#0F6E63', '#F5C518']) {
          for (final onButton in [true, false]) {
            final item = Announcement.fromJson(
                AnnouncementFixtures.hued(hex, onButton: onButton))!;
            final where = '$hex on the ${onButton ? 'button' : 'category'}, '
                '$name theme';
            expect(theme.announcementHue(item), parseHexColor(hex),
                reason: 'the hue, $where');
            for (final surface in [
              theme.announcementCardSurface,
              theme.scaffoldBackgroundColor,
            ]) {
              final fill = Color.alphaBlend(
                  theme.announcementTagColor(item), surface);
              expect(
                  contrastRatio(
                      theme.announcementTagLabel(item, surface: surface),
                      fill),
                  greaterThanOrEqualTo(minTextContrast),
                  reason: 'the tag reads at AA, $where');
            }
          }
        }
        for (final hex in ['#0D8040', '#075E54', '#0F6E63', '#F5C518']) {
          final item = Announcement.fromJson(AnnouncementFixtures.hued(hex))!;
          expect(
              contrastRatio(theme.announcementCategoryLine(item),
                  theme.announcementCardSurface),
              greaterThanOrEqualTo(minTextContrast),
              reason: 'the home card\'s category line reads at AA, $hex, '
                  '$name theme');
        }
        final plain =
            Announcement.fromJson(AnnouncementFixtures.hued(null))!;
        expect(theme.announcementHue(plain), isNull);
        expect(theme.announcementIconTileColor(plain),
            theme.announcementColors.control,
            reason: 'no hue: the tile stays neutral, $name theme');
        expect(theme.announcementTagLabel(plain),
            theme.announcementColors.muted);
      }

      // The live WhatsApp card, in both themes at 390 px.
      final item = Announcement.fromJson(AnnouncementFixtures.whatsappLive())!;
      final service = GetIt.instance<AnnouncementsService>();
      await app.tester.pumpWidget(MaterialApp(
        home: Scaffold(
          body: SafeArea(
            child: Column(children: [
              for (final MapEntry(key: name, value: theme) in themes.entries)
                Theme(
                  data: theme,
                  child: Container(
                    key: ValueKey('hue-$name'),
                    width: 390,
                    color: theme.scaffoldBackgroundColor,
                    padding: const EdgeInsets.all(StationsList.cardSideInset),
                    child: AnnouncementStaticCard(item: item, service: service),
                  ),
                ),
            ]),
          ),
        ),
      ));
      await app.pumpFor(const Duration(seconds: 1));
      for (final MapEntry(key: name, value: theme) in themes.entries) {
        final frame = find.byKey(ValueKey('hue-$name'));
        Finder inFrame(Finder finder) =>
            find.descendant(of: frame, matching: finder);
        final glyph = app.tester.widget<Icon>(inFrame(find.descendant(
            of: find.byKey(const ValueKey('announcement-icon-tile')),
            matching: find.byType(Icon))));
        expect(glyph.color, theme.announcementGlyphColor(item),
            reason: 'the glyph in the hue, $name theme');
        final label =
            app.tester.widget<Text>(inFrame(find.text(AnnouncementFixtures.whatsappJoin)));
        expect(label.style?.color, const Color(0xFFFFFFFF),
            reason: 'the admin\'s white button text, $name theme');
        expect(
            inFrame(find.byIcon(announcementIcons['whatsapp']!)),
            findsNWidgets(2),
            reason: 'the WhatsApp icon on the tile and the button, $name');
      }
    });

    announcementTest(
        "a page's YouTube links are thumbnails that open YouTube, pausing "
        'the radio', (app) async {
      server.announcements.add(AnnouncementFixtures.videos());
      await app.expectPlaying(Stations.alpha,
          since: await app.tapStation(Stations.alpha));
      await app.pullToRefresh();
      await app.waitFor(() => app.showsText(AnnouncementFixtures.videoTitle),
          reason: 'the card');
      await app.tapText(AnnouncementFixtures.videoTitle);
      await app.waitFor(
          () => app.showsText(AnnouncementFixtures.videoPageTitle),
          reason: 'the page');
      final facades = find.byKey(const ValueKey('youtube-facade'));
      await app.waitFor(() => facades.evaluate().length == 3,
          reason: 'a video, a Short and a playlist; the link in a sentence '
              'stays a link');
      expect(
          find.textContaining('on YouTube', findRichText: true),
          findsOneWidget,
          reason: 'the link inside a sentence stays text');

      final launcher = RecordingLauncher();
      final systemLauncher = UrlLauncherPlatform.instance;
      UrlLauncherPlatform.instance = launcher;
      try {
        await app.tester.tap(facades.first);
        await app.waitFor(() => launcher.launches.isNotEmpty,
            reason: 'the tap to open YouTube');
        expect(launcher.launches.single.url,
            'https://www.youtube.com/watch?v=${AnnouncementFixtures.videoId}'
            '&t=65s',
            reason: 'the canonical link, from the start time');
        expect(launcher.launches.single.mode,
            PreferredLaunchMode.externalNonBrowserApplication,
            reason: 'in the YouTube app');
        await app.waitFor(() => !app.audio.playbackState.value.playing,
            reason: 'the radio to pause for the video');
        await app.waitFor(
            () => server.announcementEvents.any((e) =>
                e['slug'] == AnnouncementFixtures.videoSlug &&
                e['type'] == 'video_play' &&
                e['provider'] == 'youtube' &&
                e['kind'] == 'video'),
            reason: 'video_play to reach the backend',
            timeout: const Duration(seconds: 15));

        // Back from YouTube, the radio stays paused, even where a return
        // starts the last station (iOS, with auto-start on).
        await app.turnOnAutoStart();
        await app.leaveAndReturn();
        await app.pumpFor(const Duration(seconds: 10));
        expect(app.audio.playbackState.value.playing, isFalse,
            reason: 'no autoplay after the video; ${app.describe()}');

        // Without the YouTube app, the browser opens it.
        launcher
          ..launches.clear()
          ..appInstalled = false;
        await app.tester.ensureVisible(facades.at(1));
        await app.tester.tap(facades.at(1));
        await app.waitFor(() => launcher.launches.length == 2,
            reason: 'the app, then the browser');
        expect(
            launcher.launches.map((launch) => launch.mode),
            [
              PreferredLaunchMode.externalNonBrowserApplication,
              PreferredLaunchMode.externalApplication,
            ],
            reason: 'the browser when no app takes it');
        expect(launcher.launches.last.url,
            'https://www.youtube.com/shorts/${AnnouncementFixtures.shortId}');
      } finally {
        UrlLauncherPlatform.instance = systemLauncher;
      }
      expect(find.byType(WebViewWidget), findsNothing,
          reason: 'no player inside the app');
    });

    announcementTest('a launch forgets what the removed "later" button kept',
        (app) async {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString('announcements_snoozed',
          '{"${AnnouncementFixtures.verseSlug}":"2099-01-01T00:00:00Z"}');
      await app.coldStartAnnouncements();
      await app.waitFor(() => !prefs.containsKey('announcements_snoozed'),
          reason: 'the old snoozes to be removed');
    });

    /// Expects the Share-A-Thon [description] whole, within the card's
    /// lines, its second paragraph starting a line of its own.
    Future<void> expectWholeDescription(RadioApp app, Finder description,
        {required String where}) async {
      final paragraph = app.tester.renderObject<RenderParagraph>(
          find.descendant(of: description, matching: find.byType(RichText)));
      const first = AnnouncementFixtures.shareAThonFirstLine;
      const second = AnnouncementFixtures.shareAThonSecondLine;
      expect(paragraph.text.toPlainText(), '$first\n$second',
          reason: 'the two paragraphs, a line break between them, $where');
      expect(paragraph.didExceedMaxLines, isFalse,
          reason: 'the whole description shows, "Donează" included, $where');
      final boxes = paragraph.getBoxesForSelection(TextSelection(
          baseOffset: 0, extentOffset: first.length + 1 + second.length));
      final lines = boxes.map((box) => box.top.round()).toSet().length;
      expect(lines, lessThanOrEqualTo(StationTileMetrics.descriptionLines),
          reason: 'at most ${StationTileMetrics.descriptionLines} lines, '
              '$where');
      final firstEnd = paragraph
          .getBoxesForSelection(TextSelection(
              baseOffset: first.length - 1, extentOffset: first.length))
          .single;
      final secondStart = paragraph
          .getBoxesForSelection(TextSelection(
              baseOffset: first.length + 1, extentOffset: first.length + 2))
          .single;
      expect(secondStart.top, greaterThan(firstEnd.top),
          reason: 'the second paragraph below the first, $where');
      expect(secondStart.left, closeTo(0, 0.5),
          reason: 'the second paragraph at the start of a line, $where');
      debugPrint('Share-A-Thon description, $where: $lines lines');
    }

    /// Taps "Donează" in [description] and expects the donation page to
    /// open in the browser.
    Future<void> expectLinkOpens(RadioApp app, Finder description) async {
      final launcher = RecordingLauncher();
      final systemLauncher = UrlLauncherPlatform.instance;
      UrlLauncherPlatform.instance = launcher;
      try {
        await tapText(app, description, AnnouncementFixtures.shareAThonLink);
        await app.waitFor(() => launcher.launches.isNotEmpty,
            reason: 'the link to open');
        expect(launcher.launches.single.url,
            AnnouncementFixtures.shareAThonDonateUrl,
            reason: 'the link, not the card\'s button');
        expect(launcher.launches.single.mode,
            PreferredLaunchMode.externalApplication);
      } finally {
        UrlLauncherPlatform.instance = systemLauncher;
      }
    }

    /// Serves [items] in this order with [settings] and starts the app
    /// again, so the card starts afresh with [shown] of them (all unless
    /// given).
    Future<void> launchWith(
      RadioApp app,
      List<Map<String, Object?>> items, {
      Map<String, Object?> settings = const {},
      int? shown,
    }) async {
      // A healthy API, even when this test is the run's first, slow one.
      server.conditions.restore();
      server
        ..announcements.clear()
        ..announcements.addAll(items)
        ..announcementSettings = {
          ...FakeRadioServer.defaultAnnouncementSettings,
          ...settings,
        };
      await app.coldStartAnnouncements();
      final count = shown ?? items.length;
      // One announcement alone has no count.
      await app.waitFor(
          () => count > 1
              ? app.showsPosition('1 din $count')
              : RadioApp.announcementCard.hitTestable().evaluate().isNotEmpty,
          reason: 'the card; ${app.describe()}');
      // A list that comes after the first frame grows the card in: let it
      // settle before tapping its buttons.
      await app.pumpFor(const Duration(seconds: 1));
    }

    /// Lets [duration] pass and expects the card still on [counter].
    Future<void> expectStays(RadioApp app, String counter,
        {Duration duration = const Duration(seconds: 7),
        required String reason}) async {
      await app.pumpFor(duration);
      expect(app.showsPosition(counter), isTrue,
          reason: '$reason; ${app.describe()}');
    }

    Future<void> waitForCounter(RadioApp app, String counter,
            {required String reason}) =>
        app.waitFor(() => app.showsPosition(counter),
            reason: reason, timeout: const Duration(seconds: 8));

    announcementTest("the card keeps the server's order", (app) async {
      // Positions 1, 2, 0: the list order wins over any number.
      await launchWith(app, [
        AnnouncementFixtures.concert(),
        AnnouncementFixtures.newest(),
        AnnouncementFixtures.verse(),
      ]);
      expect(app.showsText(AnnouncementFixtures.concertTitle), isTrue,
          reason: 'the first in the list first; card: ${app.describeCard()}');
      await app.tapKey('announcement-next');
      await app.waitFor(() => app.showsPosition('2 din 3'), reason: 'the second');
      expect(app.showsText(AnnouncementFixtures.newestTitle), isTrue);
      await app.tapKey('announcement-next');
      await app.waitFor(() => app.showsPosition('3 din 3'), reason: 'the third');
      expect(app.showsText(AnnouncementFixtures.verseTitle), isTrue);
    });

    announcementTest(
        'rotate starts each launch one further, in the server\'s order, and '
        'paging stops at the ends of that turn', (app) async {
      final items = [
        AnnouncementFixtures.verse(),
        AnnouncementFixtures.concert(),
        AnnouncementFixtures.newest(),
      ];
      const rotate = {'rotation_mode': 'rotate'};
      await launchWith(app, items, settings: rotate);
      expect(app.showsText(AnnouncementFixtures.verseTitle), isTrue,
          reason: 'the first launch starts at the first');

      await launchWith(app, items, settings: rotate);
      expect(app.showsText(AnnouncementFixtures.concertTitle), isTrue,
          reason: 'the next launch starts at the second');
      // The turn: concert, newest, verse; the ends stop.
      await app.tapKey('announcement-previous');
      expect(app.showsPosition('1 din 3'), isTrue,
          reason: 'nothing before the start of the turn');
      for (final (counter, title) in [
        ('2 din 3', AnnouncementFixtures.newestTitle),
        ('3 din 3', AnnouncementFixtures.verseTitle),
      ]) {
        await app.tapKey('announcement-next');
        await app.waitFor(
            () => app.showsPosition(counter) && app.showsText(title),
            reason: '$counter, "$title"');
      }
      await app.tapKey('announcement-next');
      expect(app.showsPosition('3 din 3'), isTrue,
          reason: 'nothing after the end of the turn');
    });

    announcementTest(
        'autoplay moves on by itself to the last one, at the tallest '
        "one's height all along", (app) async {
      await launchWith(app, [
        AnnouncementFixtures.titleOnly(),
        AnnouncementFixtures.concert(),
        AnnouncementFixtures.verse(),
      ], settings: {'autoplay_seconds': 3});
      final card = RadioApp.announcementCard;
      final height = app.tester.getSize(card).height;
      await waitForCounter(app, '2 din 3', reason: 'the first move');
      await app.pumpFor(const Duration(seconds: 1));
      expect(app.tester.getSize(card).height, height,
          reason: 'the title-only card was already as tall as the tallest');
      await waitForCounter(app, '3 din 3', reason: 'the second move');
      await expectStays(app, '3 din 3',
          reason: 'it stops at the last one, without going round');
      expect(app.tester.getSize(card).height, height);
    });

    announcementTest(
        'autoplay waits while the card is touched, half off the screen or '
        'the app is in the background', (app) async {
      await launchWith(app, [
        AnnouncementFixtures.verse(),
        AnnouncementFixtures.concert(),
        AnnouncementFixtures.newest(),
        AnnouncementFixtures.titleOnly(),
      ], settings: {'autoplay_seconds': 3});

      final touch = await app.tester
          .startGesture(app.tester.getCenter(RadioApp.announcementCard));
      await expectStays(app, '1 din 4', reason: 'a finger on the card');
      await touch.cancel();
      await waitForCounter(app, '2 din 4', reason: 'on once let go');

      await app.scrollStations();
      await app.pumpFor(const Duration(seconds: 7));
      await app.scrollStations(up: true);
      // Read once back: off the screen the counter can't be found.
      expect(app.showsPosition('2 din 4'), isTrue,
          reason: 'no move while the card was scrolled away');
      await waitForCounter(app, '3 din 4', reason: 'on once back');

      app.goToBackground();
      await expectStays(app, '3 din 4', reason: 'the app in the background');
      await app.comeBack();
      await waitForCounter(app, '4 din 4', reason: 'on once back');
    });

    announcementTest(
        'autoplay stops for good after a swipe or an arrow, and '
        'is off with reduced motion', (app) async {
      final items = [
        AnnouncementFixtures.verse(),
        AnnouncementFixtures.concert(),
        AnnouncementFixtures.newest(),
      ];
      const autoplay = {'autoplay_seconds': 3};

      await launchWith(app, items, settings: autoplay);
      await app.swipeAnnouncement();
      await expectStays(app, '2 din 3', reason: 'stopped by a swipe');

      await launchWith(app, items, settings: autoplay);
      await app.tapKey('announcement-next');
      await expectStays(app, '2 din 3', reason: 'stopped by an arrow');

      final dispatcher = app.tester.platformDispatcher;
      dispatcher.accessibilityFeaturesTestValue =
          const FakeAccessibilityFeatures(disableAnimations: true);
      try {
        await launchWith(app, items, settings: autoplay);
        await expectStays(app, '1 din 3', reason: 'off with reduced motion');
      } finally {
        dispatcher.clearAccessibilityFeaturesTestValue();
      }

    });

    announcementTest(
        'the card swipes and steps with its buttons, and a tap opens its page',
        (app) async {
      await showAnnouncements(app);
      expect(app.showsPosition('1 din 2'), isTrue, reason: app.describe());

      await app.swipeAnnouncement();
      await app.waitFor(() => app.showsText(AnnouncementFixtures.concertTitle),
          reason: 'the second announcement after a swipe');
      expect(app.showsPosition('2 din 2'), isTrue);

      // The buttons stop at the ends: the way out is disabled there, and a
      // tap on it changes nothing.
      final semantics = app.tester.ensureSemantics();
      void expectEnabled(String button, bool enabled) => expect(
            app.tester.getSemantics(find.byKey(ValueKey(button))),
            isSemantics(hasEnabledState: true, isEnabled: enabled),
            reason: '$button is ${enabled ? 'enabled' : 'disabled'}',
          );
      Future<void> step(String button, String counter, String title) async {
        await app.tapKey(button);
        await app.waitFor(
            () => app.showsPosition(counter) && app.showsText(title),
            reason: '$button to show $counter, "$title"');
      }

      expectEnabled('announcement-next', false);
      expectEnabled('announcement-previous', true);
      await step('announcement-next', '2 din 2',
          AnnouncementFixtures.concertTitle);
      await step('announcement-previous', '1 din 2',
          AnnouncementFixtures.verseTitle);
      expectEnabled('announcement-previous', false);
      expectEnabled('announcement-next', true);
      await step('announcement-previous', '1 din 2',
          AnnouncementFixtures.verseTitle);
      await step('announcement-next', '2 din 2',
          AnnouncementFixtures.concertTitle);
      semantics.dispose();

      await app.tapText(AnnouncementFixtures.concertTitle);
      await app.waitFor(() => app.showsText(AnnouncementFixtures.pageTitle),
          reason: 'the announcement page to open');
      await app.waitFor(() => app.showsText(AnnouncementFixtures.pageHeading),
          reason: 'the page markdown, from the single announcement');
      await app.waitFor(
          () => server.announcementEvents.any((e) =>
              e['slug'] == AnnouncementFixtures.concertSlug &&
              e['type'] == 'clicked' &&
              e['target'] == 'card'),
          reason: 'the card tap to reach the backend');

      await app.tapTooltip('Înapoi');
      await app.waitFor(() => app.showsText(AnnouncementFixtures.concertTitle),
          reason: 'Home with the card, after the page');
    });

    announcementTest(
        '"Ascunde" hides one announcement for good and closes the card: the '
        'next one comes at the next launch or pull-to-refresh', (app) async {
      Future<void> hideAndExpectNoCard() async {
        await app.tapDismiss();
        await app.waitFor(() => RadioApp.announcementCard.evaluate().isEmpty,
            reason: 'the card to close, with others left to show');
      }

      final items = [
        AnnouncementFixtures.verse(),
        AnnouncementFixtures.concert(),
        AnnouncementFixtures.newest(),
      ];
      const rotate = {'rotation_mode': 'rotate'};
      await launchWith(app, items, settings: rotate);
      expect(app.showsText(AnnouncementFixtures.verseTitle), isTrue);
      await hideAndExpectNoCard();

      // Neither another station nor the list read again (a return to the
      // app) is a load.
      await app.tapStation(Stations.beta);
      await GetIt.instance<AnnouncementsService>().refresh();
      await app.pumpFor(const Duration(seconds: 2));
      await app.scrollToTop();
      expect(RadioApp.announcementCard, findsNothing,
          reason: 'nothing takes its place before the next load');

      await app.pullToRefresh();
      await app.waitFor(
          () =>
              app.showsPosition('1 din 2') &&
              app.showsText(AnnouncementFixtures.concertTitle),
          reason: 'the next one after a pull; card: ${app.describeCard()}');
      await hideAndExpectNoCard();

      await app.coldStartAnnouncements();
      await app.waitFor(() => app.showsText(AnnouncementFixtures.newestTitle),
          reason: 'the last one at the next launch');
      expect(app.showsPosition('1 din 1'), isFalse, reason: 'it is alone');
      await hideAndExpectNoCard();

      final prefs = await SharedPreferences.getInstance();
      await prefs.reload();
      expect(
        prefs.getStringList('announcements_dismissed'),
        unorderedEquals([
          AnnouncementFixtures.verseSlug,
          AnnouncementFixtures.concertSlug,
          AnnouncementFixtures.newestSlug,
        ]),
        reason: 'the hidden slugs are saved on the device',
      );

      await app.coldStartAnnouncements();
      await app.pumpFor(const Duration(seconds: 3));
      expect(RadioApp.announcementCard, findsNothing,
          reason: 'a hidden announcement does not come back');
      await app.waitFor(
          () =>
              server.announcementEvents
                  .where((e) => e['type'] == 'dismissed')
                  .length ==
              3,
          reason: 'the three dismissals to reach the backend',
          timeout: const Duration(seconds: 15));
    });

    announcementTest(
        'after "Ascunde" on one the listener paged to, the next launch goes '
        'on with the one after it', (app) async {
      final items = [
        AnnouncementFixtures.verse(),
        AnnouncementFixtures.concert(),
        AnnouncementFixtures.newest(),
      ];
      const rotate = {'rotation_mode': 'rotate'};
      await launchWith(app, items, settings: rotate);
      await app.tapKey('announcement-next');
      await app.tapKey('announcement-next');
      await app.waitFor(() => app.showsPosition('3 din 3'), reason: 'the last');
      await app.tapDismiss();
      await app.waitFor(() => RadioApp.announcementCard.evaluate().isEmpty,
          reason: 'the card to close');
      await launchWith(app, items, settings: rotate, shown: 2);
      expect(app.showsText(AnnouncementFixtures.verseTitle), isTrue,
          reason: 'after the last, the first; card: ${app.describeCard()}');
    });

    for (final (gone, rule, left) in [
      ('was seen for the last time', {'max_impressions': 1}, 2),
      ('left after its seconds', {'hide_after_seconds': 2}, 3),
    ]) {
      announcementTest(
          'after "Ascunde", the next launch goes on with the one after it, '
          'also when the one before it $gone', (app) async {
        final items = [
          {...AnnouncementFixtures.verse(), ...rule},
          AnnouncementFixtures.concert(),
          AnnouncementFixtures.newest(),
          AnnouncementFixtures.poll(),
        ];
        const rotate = {'rotation_mode': 'rotate'};
        await launchWith(app, items, settings: rotate);
        await app.pumpFor(const Duration(seconds: 4));
        if (!app.showsText(AnnouncementFixtures.concertTitle)) {
          await app.tapKey('announcement-next');
        }
        await app.waitFor(
            () => app.showsText(AnnouncementFixtures.concertTitle),
            reason: 'the second; card: ${app.describeCard()}');
        await app.tapDismiss();
        await app.waitFor(() => RadioApp.announcementCard.evaluate().isEmpty,
            reason: 'the card to close');
        await launchWith(app, items, settings: rotate, shown: left);
        expect(app.showsText(AnnouncementFixtures.newestTitle), isTrue,
            reason: 'the third; card: ${app.describeCard()}');
      });
    }

    announcementTest(
        "\"Ascunde\" on the playing station's own one closes the card too, and "
        'the next launch starts with the home one that was behind it',
        (app) async {
      final items = [
        AnnouncementFixtures.verse(),
        AnnouncementFixtures.shareAThon(Stations.alpha.slug),
        AnnouncementFixtures.concert(),
      ];
      const rotate = {'rotation_mode': 'rotate'};
      await app.tapStation(Stations.alpha);
      await launchWith(app, items, settings: rotate);
      expect(app.showsText(AnnouncementFixtures.shareAThonTitle), isTrue,
          reason: 'its own leads; card: ${app.describeCard()}');
      await app.tapDismiss();
      await app.waitFor(() => RadioApp.announcementCard.evaluate().isEmpty,
          reason: 'the card to close');
      await launchWith(app, items, settings: rotate, shown: 2);
      expect(app.showsText(AnnouncementFixtures.verseTitle), isTrue,
          reason: 'the first home one; card: ${app.describeCard()}');
    });

    test("the hide rules agree with the backend's shared cases", (_) async {
      final cases = jsonDecode(announcementHideRuleCases) as Map;
      for (final entry in cases['hide_cases'] as List) {
        final rules = AnnouncementHideRules.fromJson(entry['rules'] as Map);
        final reason =
            rules.hideReason(_countsFromCase(entry['counts'] as Map));
        expect(reason?.apiName, entry['hidden_by'], reason: entry['name']);
      }
      for (final entry in cases['show_again_cases'] as List) {
        final rules = AnnouncementHideRules.fromJson(entry['rules'] as Map);
        final counts = _countsFromCase(entry['counts'] as Map);
        expect(rules.comesBack(counts), entry['comes_back'],
            reason: '${entry['name']}: comes back');
        expect(rules.isHidden(counts), entry['hidden'],
            reason: '${entry['name']}: hidden');
        expect(rules.onVisit(counts).shown, !(entry['hidden'] as bool),
            reason: '${entry['name']}: shown at the visit');
      }
      // Visit steps: 'v' shows (one impression), '-' hidden, 'v+c' shows
      // and its button is clicked, 'x' shows and is closed. Event steps:
      // 'o' another announcement seen, 'p' a playback of any station,
      // 'p:<slug>' of that station.
      for (final entry in cases['timelines'] as List) {
        final rules = AnnouncementHideRules.fromJson(entry['rules'] as Map);
        var counts = const AnnouncementCounts();
        final steps = (entry['steps'] as List).cast<String>();
        for (final (i, step) in steps.indexed) {
          if (step == 'o') {
            counts = rules.onOtherImpression(counts);
            continue;
          }
          if (step == 'p' || step.startsWith('p:')) {
            final station = step == 'p' ? 'any-station' : step.substring(2);
            counts = rules.onPlayback(counts, station);
            continue;
          }
          final visit = rules.onVisit(counts);
          counts = visit.counts;
          expect(visit.shown, step != '-',
              reason: '${entry['name']}: step ${i + 1} ("$step")');
          if (!visit.shown) continue;
          counts = rules.onImpression(counts);
          if (step == 'v+c') counts = rules.onClick(counts);
          if (step == 'x') counts = counts.copyWith(dismissed: true);
        }
      }
      for (final entry in cases['click_cases'] as List) {
        final rules = AnnouncementHideRules.fromJson({
          'hide_after_clicks': 1,
          'hide_click_target': entry['hide_click_target']
        });
        final event = entry['event'] as Map;
        expect(
            rules.countsClick(
                event['type'] as String, event['target'] as String?),
            entry['counts'],
            reason: entry['name']);
      }
    });

    /// Taps the verse's button, which would open WhatsApp, with the
    /// system's link opener stood in for, so the app stays on screen.
    Future<void> clickVerseButton(RadioApp app) async {
      final launcher = RecordingLauncher();
      final systemLauncher = UrlLauncherPlatform.instance;
      UrlLauncherPlatform.instance = launcher;
      try {
        await app.tapText('Join the group');
        await app.waitFor(() => launcher.launches.isNotEmpty,
            reason: 'the button to open its link');
      } finally {
        UrlLauncherPlatform.instance = systemLauncher;
      }
    }

    /// Starts the announcements anew, as the next launch, and gives the
    /// card on screen the time to count as seen.
    Future<bool> verseShowsAtNextLaunch(RadioApp app) async {
      await app.coldStartAnnouncements();
      await app.pumpFor(const Duration(seconds: 3));
      return app.showsText(AnnouncementFixtures.verseTitle);
    }

    announcementTest(
        'hide_after_clicks: 1 takes the card away at the click, for good',
        (app) async {
      server.announcements.add({
        ...AnnouncementFixtures.verse(),
        'hide_after_clicks': 1,
        'hide_click_target': 'main',
      });
      await app.pullToRefresh();
      await app.waitFor(() => app.showsText(AnnouncementFixtures.verseTitle),
          reason: 'the card before the click');
      await clickVerseButton(app);
      await app.waitFor(() => RadioApp.announcementCard.evaluate().isEmpty,
          reason: 'the card to go at the click; ${app.describeCard()}');
      await app.waitFor(
          () => server.announcementEvents.any((e) =>
              e['slug'] == AnnouncementFixtures.verseSlug &&
              e['type'] == 'clicked' &&
              e['target'] == 'button'),
          reason: 'the click to reach the backend');
      expect(await verseShowsAtNextLaunch(app), isFalse,
          reason: 'a clicked announcement does not come back');
    });

    announcementTest(
        'hide_after_clicks: 1 with impressions_after_click: 1 shows it once '
        'more after the click, then hides it', (app) async {
      server.announcements.add({
        ...AnnouncementFixtures.verse(),
        'hide_after_clicks': 1,
        'impressions_after_click': 1,
      });
      await app.pullToRefresh();
      await app.waitFor(() => app.showsText(AnnouncementFixtures.verseTitle),
          reason: 'the card before the click');
      await clickVerseButton(app);
      await app.pumpFor(const Duration(seconds: 2));
      expect(app.showsText(AnnouncementFixtures.verseTitle), isTrue,
          reason: 'the card stays after the click: a reminder follows');
      expect(await verseShowsAtNextLaunch(app), isTrue,
          reason: 'the one reminder after the click');
      expect(await verseShowsAtNextLaunch(app), isFalse,
          reason: 'hidden once its reminder was seen');
    });

    announcementTest(
        'show_again_*: seen once, it comes back once after a launch hidden',
        (app) async {
      server.announcements.add({
        ...AnnouncementFixtures.verse(),
        'max_impressions': 1,
        'count_on': 'visits',
        'show_again_times': 1,
        'show_again_after': 1,
      });
      await app.pullToRefresh();
      await app.waitFor(() => app.showsText(AnnouncementFixtures.verseTitle),
          reason: 'the card at its first launch');
      await app.pumpFor(const Duration(seconds: 3));
      final launches = [
        for (var i = 0; i < 4; i++) await verseShowsAtNextLaunch(app),
      ];
      expect(launches, [false, true, false, false],
          reason: 'hidden one launch, back once, then hidden for good');
      final prefs = await SharedPreferences.getInstance();
      expect(
          jsonDecode(prefs.getString('announcements_returns') ?? '{}')
              [AnnouncementFixtures.verseSlug],
          1,
          reason: 'the device remembers it came back once');
    });

    announcementTest('show_again_* never brings back a closed card',
        (app) async {
      server.announcements.add({
        ...AnnouncementFixtures.verse(),
        'max_impressions': 5,
        'count_on': 'visits',
        'show_again_times': 3,
        'show_again_after': 1,
      });
      await app.pullToRefresh();
      await app.waitFor(() => app.showsText(AnnouncementFixtures.verseTitle),
          reason: 'the card before closing it');
      await app.tapDismiss();
      await app.waitFor(() => RadioApp.announcementCard.evaluate().isEmpty,
          reason: 'the card to go once closed');
      for (var i = 0; i < 3; i++) {
        expect(await verseShowsAtNextLaunch(app), isFalse,
            reason: 'closed: launch ${i + 1} after closing');
      }
    });

    announcementTest(
        'show_after counted in playbacks: it waits for a station heard',
        (app) async {
      server.announcements.add({
        ...AnnouncementFixtures.verse(),
        'count_on': 'playbacks',
        'count_station_slugs': [Stations.alpha.slug],
        'show_after': 1,
      });
      await app.pullToRefresh();
      await app.pumpFor(const Duration(seconds: 3));
      expect(app.showsText(AnnouncementFixtures.verseTitle), isFalse,
          reason: 'no playback yet: it waits');
      expect(await verseShowsAtNextLaunch(app), isFalse,
          reason: 'a launch is no playback');

      await app.expectPlaying(Stations.alpha,
          since: await app.tapStation(Stations.alpha));
      // A playback counts once heard as long as for "Most played" (30 s).
      await app.pumpFor(const Duration(seconds: 32));
      expect(app.showsText(AnnouncementFixtures.verseTitle), isFalse,
          reason: 'a wait that ends during a launch shows it at the next');
      final prefs = await SharedPreferences.getInstance();
      expect(
          jsonDecode(prefs.getString('announcements_waited') ?? '{}')
              [AnnouncementFixtures.verseSlug],
          1,
          reason: 'the playback of alpha counted');

      expect(await verseShowsAtNextLaunch(app), isTrue,
          reason: 'it waited one playback: it shows');
      await app.pumpFor(const Duration(seconds: 3));
      expect(
          prefs.getStringList('announcements_started'),
          contains(AnnouncementFixtures.verseSlug),
          reason: 'seen once, show_after is over');
    });

    announcementTest('a share button opens the system share sheet',
        (app) async {
      const link = 'https://www.radiocrestin.ro/descarca';
      const text = 'Ascultă și tu Radio Creștin';
      server.announcements.add({
        ...AnnouncementFixtures.verse(),
        'button': {
          ...AnnouncementFixtures.verse()['button']! as Map,
          'action': {'type': 'share', 'url': link, 'share_text': text},
        },
      });
      final messenger = app.tester.binding.defaultBinaryMessenger;
      const channel = MethodChannel('dev.fluttercommunity.plus/share');
      final shared = <Map<Object?, Object?>>[];
      messenger.setMockMethodCallHandler(channel, (call) async {
        if (call.method == 'share') shared.add(call.arguments as Map);
        return 'dev.fluttercommunity.plus/share/unavailable';
      });
      try {
        await app.pullToRefresh();
        await app.waitFor(
            () => app.showsText(AnnouncementFixtures.verseTitle),
            reason: 'the share announcement');
        await app.tapText('Join the group');
        await app.waitFor(() => shared.isNotEmpty,
            reason: 'the system share sheet to open');
        expect(shared.single['text'], '$text\n$link',
            reason: "the announcement's text, then its link");
        await app.waitFor(
            () => server.announcementEvents.any((e) =>
                e['type'] == 'clicked' &&
                e['slug'] == AnnouncementFixtures.verseSlug),
            reason: 'the click to reach the backend',
            timeout: const Duration(seconds: 15));
      } finally {
        messenger.setMockMethodCallHandler(channel, null);
      }
    });

    announcementTest(
        'a list without the click rules shows a clicked card as before',
        (app) async {
      server.announcements.add(AnnouncementFixtures.verse());
      await app.pullToRefresh();
      await app.waitFor(() => app.showsText(AnnouncementFixtures.verseTitle),
          reason: 'the card before the click');
      await clickVerseButton(app);
      expect(await verseShowsAtNextLaunch(app), isTrue,
          reason: 'no rules: clicks never hide it');
    });

    announcementTest("an admin's own SVG icon shows on the card", (app) async {
      server.announcements.add(AnnouncementFixtures.svgIcon(server.baseUrl));
      await app.pullToRefresh();
      await app.waitFor(() => app.showsText(AnnouncementFixtures.svgIconTitle),
          reason: 'the card with its own icon');
      await app.waitFor(
          () => find
              .descendant(
                  of: RadioApp.announcementCard,
                  matching: find.byType(SvgPicture))
              .evaluate()
              .isNotEmpty,
          reason: 'the SVG drawn in the icon tile; ${app.describeCard()}');
      expect(
          server.requests.any((r) => r.path == '/images/e2e-icon.svg'), isTrue,
          reason: 'the icon fetched from its URL');
    });

    announcementTest(
        "the station playing leads the home card with its own announcements",
        (app) async {
      server.announcements
        ..add(AnnouncementFixtures.stationNews(Stations.beta.slug))
        ..add(AnnouncementFixtures.verse());
      await app.tapStation(Stations.alpha);
      await app.pullToRefresh();
      await app.waitFor(() => app.showsText(AnnouncementFixtures.verseTitle),
          reason: 'the home announcement while another station plays');
      expect(app.showsText(AnnouncementFixtures.stationNewsTitle), isFalse,
          reason: "another station's announcement stays out of the card");

      await app.tapStation(Stations.beta);
      await app.pullToRefresh();
      await app.waitFor(
          () => app.showsText(AnnouncementFixtures.stationNewsTitle),
          reason: "the station's own announcement first in the card; "
              '${app.describeCard()}');
      expect(app.showsText(AnnouncementFixtures.verseTitle), isFalse,
          reason: 'the home announcement comes after it');
    });

    announcementTest(
        "a station's bell opens its announcements in a full-height sheet",
        (app) async {
      server.announcements
          .add(AnnouncementFixtures.stationNews(Stations.alpha.slug));
      await app.pullToRefresh();
      await app.tapStation(Stations.alpha);
      await app.waitFor(() => app.findsKey('station-announcements-bell'),
          reason: 'the bell on the mini player');
      expect(app.findsKey('station-announcements-strip'), isFalse,
          reason: 'no strip on top of the mini player');

      await app.tapKey('station-announcements-bell');
      await app.waitFor(() => app.showsText('Anunțuri ale postului'),
          reason: "the station's announcements sheet");
      expect(app.showsText(AnnouncementFixtures.stationNewsTitle), isTrue);
      final screen = app.tester.view.physicalSize.height /
          app.tester.view.devicePixelRatio;
      expect(app.tester.getTopLeft(find.text('Anunțuri ale postului')).dy,
          lessThan(screen * 0.2),
          reason: 'the sheet rises to the top, like a page');

      await app.tapTooltip('Închide');
      await app.pumpFor(const Duration(seconds: 1));
      expect(app.findsKey('station-announcements-bell'), isTrue,
          reason: 'the bell stays');
    });

    announcementTest(
        "\"Ascunde\" in a station's sheet hides that one alone: the sheet and "
        'the home card go on with the rest', (app) async {
      final news = AnnouncementFixtures.stationNews(Stations.alpha.slug);
      await app.tapStation(Stations.alpha);
      await launchWith(app, [
        AnnouncementFixtures.verse(),
        news,
        AnnouncementFixtures.shareAThon(Stations.alpha.slug),
      ]);
      await app.tapKey('station-announcements-bell');
      await app.waitFor(() => app.showsText('Anunțuri ale postului'),
          reason: "the station's announcements sheet");
      await app.tester.tap(find
          .descendant(
              of: find.byKey(ValueKey('announcement-static-${news['slug']}')),
              matching: find.byKey(const ValueKey('announcement-dismiss')))
          .hitTestable());
      await app.pumpFor(const Duration(seconds: 1));
      expect(app.showsText(AnnouncementFixtures.stationNewsTitle), isFalse,
          reason: 'hidden in the sheet');
      if (app.showsText('Anunțuri ale postului')) {
        await app.tapTooltip('Închide');
      }
      await app.waitFor(() => app.showsPosition('1 din 2'),
          reason: 'the home card with the other two; '
              'card: ${app.describeCard()}');
      expect(app.showsText(AnnouncementFixtures.shareAThonTitle), isTrue);
    });

    announcementTest(
        "the station playing leads with all its own announcements, in the "
        "feed's order, whatever the rotation; the home ones after them, and "
        'without them, rotate as before', (app) async {
      final second = {
        ...AnnouncementFixtures.stationNews(Stations.alpha.slug),
        'position': 3,
      };
      final items = [
        AnnouncementFixtures.verse(),
        AnnouncementFixtures.shareAThon(Stations.alpha.slug),
        AnnouncementFixtures.concert(),
        second,
        AnnouncementFixtures.newest(),
      ];
      const rotate = {'rotation_mode': 'rotate'};
      bool showsStationNews() => [
            AnnouncementFixtures.shareAThonTitle,
            AnnouncementFixtures.stationNewsTitle,
          ].any((title) => find
              .descendant(
                  of: RadioApp.announcementCard, matching: find.text(title))
              .hitTestable()
              .evaluate()
              .isNotEmpty);

      // Another station: the home ones only, rotating launch by launch.
      await app.tapStation(Stations.beta);
      await launchWith(app, items, settings: rotate, shown: 3);
      expect(app.showsText(AnnouncementFixtures.verseTitle), isTrue,
          reason: 'the first launch starts at the first home one; '
              'card: ${app.describeCard()}');
      await launchWith(app, items, settings: rotate, shown: 3);
      expect(app.showsText(AnnouncementFixtures.concertTitle), isTrue,
          reason: 'the next launch starts one further; '
              'card: ${app.describeCard()}');

      // Its own station: its two first, as listed, then the home ones
      // from this launch's start (the second).
      Future<void> expectTurn(List<String> titles) async {
        for (final (index, title) in titles.indexed) {
          if (index > 0) await app.tapKey('announcement-next');
          final counter = '${index + 1} din ${titles.length}';
          await app.waitFor(
              () => app.showsPosition(counter) && app.showsText(title),
              reason: '$counter, "$title"; card: ${app.describeCard()}');
        }
      }

      const own = [
        AnnouncementFixtures.shareAThonTitle,
        AnnouncementFixtures.stationNewsTitle,
      ];
      await app.tapStation(Stations.alpha);
      await app.scrollToTop();
      await expectTurn([
        ...own,
        AnnouncementFixtures.concertTitle,
        AnnouncementFixtures.newestTitle,
        AnnouncementFixtures.verseTitle,
      ]);

      // A launch while it plays: its own still lead, and the home ones
      // start one further (the third).
      await launchWith(app, items, settings: rotate);
      await expectTurn([
        ...own,
        AnnouncementFixtures.newestTitle,
        AnnouncementFixtures.verseTitle,
        AnnouncementFixtures.concertTitle,
      ]);

      // Back on another station: the home ones, from this launch's start,
      // and the one on screen (the last) stays there.
      await app.tapStation(Stations.beta);
      await app.scrollToTop();
      for (final (counter, title) in [
        ('3 din 3', AnnouncementFixtures.concertTitle),
        ('2 din 3', AnnouncementFixtures.verseTitle),
        ('1 din 3', AnnouncementFixtures.newestTitle),
      ]) {
        if (counter != '3 din 3') await app.tapKey('announcement-previous');
        await app.waitFor(
            () => app.showsPosition(counter) && app.showsText(title),
            reason: 'the home ones, $counter "$title"; '
                'card: ${app.describeCard()}');
      }
      expect(showsStationNews(), isFalse);
    });

    announcementTest(
        "the Share-A-Thon card, led by its station playing, shows its whole "
        'description, the second paragraph on a line of its own, and its '
        'link opens', (app) async {
      await app.tapStation(Stations.beta);
      await launchWith(app, [
        AnnouncementFixtures.verse(),
        AnnouncementFixtures.shareAThon(Stations.alpha.slug),
      ], shown: 1);
      await app.tapStation(Stations.alpha);
      await app.scrollToTop();
      await app.waitFor(
          () =>
              app.showsPosition('1 din 2') &&
              app.showsText(AnnouncementFixtures.shareAThonTitle),
          reason: 'the Share-A-Thon card first; card: ${app.describeCard()}');
      await app.pumpFor(const Duration(seconds: 1));
      final width = app.tester.getSize(find.byType(Scaffold).first).width;
      final description = find
          .descendant(
              of: find.byKey(const ValueKey(
                  'announcement-${AnnouncementFixtures.shareAThonSlug}')),
              matching: find.byType(InlineMarkdownText))
          .hitTestable()
          .first;
      await expectWholeDescription(app, description,
          where: 'Home, ${width.round()} px wide');
      await expectLinkOpens(app, description);
    });

    announcementTest(
        'the Share-A-Thon description fits whole at 375 and 402 px, its '
        'second paragraph on a line of its own', (app) async {
      final items = [
        Announcement.fromJson(
            AnnouncementFixtures.shareAThon(Stations.alpha.slug))!,
        Announcement.fromJson(AnnouncementFixtures.verse())!,
      ];
      final service = GetIt.instance<AnnouncementsService>();
      for (final width in [375.0, 402.0]) {
        await app.tester.pumpWidget(MaterialApp(
          theme: darkTheme,
          home: Scaffold(
            body: Builder(
              builder: (context) => MediaQuery(
                data: MediaQuery.of(context).copyWith(
                    size: Size(width, MediaQuery.of(context).size.height)),
                child: Align(
                  alignment: Alignment.topLeft,
                  child: SizedBox(
                    width: width,
                    // Two announcements, as production has: the arrows show.
                    child: AnnouncementCard(
                      items: items,
                      service: service,
                      margin: const EdgeInsets.all(StationsList.cardSideInset),
                    ),
                  ),
                ),
              ),
            ),
          ),
        ));
        await app.pumpFor(const Duration(milliseconds: 600));
        final description =
            find.byType(InlineMarkdownText).hitTestable().first;
        await expectWholeDescription(app, description,
            where: '${width.toInt()} px');
        await expectLinkOpens(app, description);
        expect(app.tester.takeException(), isNull, reason: 'no overflow');
      }
    });

    announcementTest(
        "a description's blank line starts a new line, as the API's "
        'body_html; a single line break is a space; links work on any line',
        (app) async {
      final tapped = <String>[];
      final cases = {
        'One\nTwo': 'One Two',
        'One\n\nTwo': 'One\nTwo',
        'One\r\n \r\n\r\nTwo\n': 'One\nTwo',
        'One\n\nTwo\nthree\n\n**Four** [five](https://example.com/5)':
            'One\nTwo three\nFour five',
      };
      await app.tester.pumpWidget(MaterialApp(
        home: Scaffold(
          body: Column(children: [
            for (final (index, markdown) in cases.keys.indexed)
              InlineMarkdownText(
                markdown,
                key: ValueKey('markdown-$index'),
                style: const TextStyle(fontSize: 14),
                strongColor: Colors.black,
                emphasisColor: Colors.black,
                linkColor: Colors.blue,
                onTapLink: tapped.add,
              ),
          ]),
        ),
      ));
      await app.tester.pump();
      for (final (index, MapEntry(key: markdown, value: text))
          in cases.entries.indexed) {
        final paragraph = app.tester.renderObject<RenderParagraph>(find
            .descendant(
                of: find.byKey(ValueKey('markdown-$index')),
                matching: find.byType(RichText))
            .first);
        expect(paragraph.text.toPlainText(), text,
            reason: 'the text of ${jsonEncode(markdown)}');
      }
      await tapText(app, find.byKey(const ValueKey('markdown-3')), 'five');
      expect(tapped, ['https://example.com/5'],
          reason: 'the link after a paragraph break opens');
    });

    announcementTest('a form opens in a sheet, themed like the app',
        (app) async {
      server.announcements.add(AnnouncementFixtures.poll());
      await app.pullToRefresh();
      await app.waitFor(() => app.showsText(AnnouncementFixtures.formButton),
          reason: 'the poll card');

      await app.tapText(AnnouncementFixtures.formButton);
      await app.waitFor(
          () => server.requests.any((r) =>
              r.path ==
                  '/api/v1/forms/${AnnouncementFixtures.formSlug}/page/' &&
              {'dark', 'light'}.contains(r.query['theme'])),
          reason: 'the form page to load with the theme');
      final page = server.requests.lastWhere((r) =>
          r.path == '/api/v1/forms/${AnnouncementFixtures.formSlug}/page/');
      expect(page.query.containsKey('device_id'), isFalse,
          reason: 'the device stays in the fragment, out of the cache key');
      await app.waitFor(() => !app.findsKey('form-skeleton'),
          reason: 'the page to say it is ready',
          timeout: const Duration(seconds: 30));

      await app.tapTooltip('Închide');
      await app.waitFor(() => app.showsText(AnnouncementFixtures.formButton),
          reason: 'Home again after closing the form');
    });
  });

  group('Stories', () {
    /// Runs [body] from a device that never saw a story, and leaves none
    /// behind for the tests after it.
    void storyTest(
      String description,
      Future<void> Function(RadioApp app) body,
    ) =>
        test(description, (app) async {
          await _forgetStories(app);
          try {
            await body(app);
          } finally {
            server.stories.clear();
            await _forgetStories(app);
          }
        });

    Story story(Map<String, Object?> json) => Story.fromJson(json)!;
    String base() => server.baseUrl;

    test('the display rules: due, highlighted, max shows and auto-open',
        (app) async {
      final now = DateTime.utc(2026, 12, 2, 18);
      final daily = story({
        ...StoryFixtures.autoOpen(base(), everyDays: 3, everyActions: 10),
      });
      final once = story(StoryFixtures.autoOpen(base(), maxShows: 2));
      final schedule = StorySchedule(now: now, actions: 30);
      StoryHistory shown({int shows = 1, int daysAgo = 0, int actions = 30}) =>
          StoryHistory(
            shows: shows,
            lastShownAt: now.subtract(Duration(days: daysAgo)),
            actionsAtLastShow: actions,
            seenSlides: {for (final s in daily.slides) s.id},
          );

      expect(schedule.isDue(daily, StoryHistory.none), isTrue,
          reason: 'never shown: due');
      expect(schedule.isDue(daily, shown(daysAgo: 1)), isFalse,
          reason: 'shown yesterday, no actions since');
      expect(schedule.isDue(daily, shown(daysAgo: 3)), isTrue,
          reason: 'every_days reached');
      expect(schedule.isDue(daily, shown(daysAgo: 1, actions: 20)), isTrue,
          reason: 'every_actions reached first');
      expect(schedule.isDue(once, shown(daysAgo: 30)), isFalse,
          reason: 'no interval: due only until its first show');
      expect(schedule.isListed(once, shown()), isTrue);
      expect(schedule.isListed(once, shown(shows: 2)), isFalse,
          reason: 'max_shows reached: it leaves the bar');
      expect(schedule.isHighlighted(daily, shown(daysAgo: 1)), isFalse);
      expect(
          schedule.isHighlighted(
              daily,
              StoryHistory(
                  shows: 1, lastShownAt: now, actionsAtLastShow: 30)),
          isTrue,
          reason: 'a slide never seen keeps the ring coloured');
      final ended = story({
        ...StoryFixtures.verse(base()),
        'ends_at': now.toIso8601String(),
      });
      expect(schedule.isListed(ended, StoryHistory.none), isFalse,
          reason: 'its window ended');

      final seen = story(StoryFixtures.verse(base()));
      final fresh = story(StoryFixtures.teaser(base()));
      final histories = {
        seen.slug: StoryHistory(
          shows: 1,
          lastShownAt: now.subtract(const Duration(days: 1)),
          actionsAtLastShow: 30,
          seenSlides: {for (final slide in seen.slides) slide.id},
        ),
      };
      StoryHistory historyOf(String slug) =>
          histories[slug] ?? StoryHistory.none;
      expect(schedule.bar([seen, fresh], historyOf).map((s) => s.slug),
          [fresh.slug, seen.slug],
          reason: 'due stories first');

      Story? autoOpen({bool openedThisLaunch = false, int? lastAt}) =>
          schedule.autoOpen([seen, daily], historyOf,
              openedThisLaunch: openedThisLaunch,
              actionsAtLastAutoOpen: lastAt,
              gapActions: 20);
      expect(autoOpen()?.slug, daily.slug,
          reason: 'the first due story that opens by itself');
      expect(autoOpen(openedThisLaunch: true), isNull,
          reason: 'one per app open');
      expect(autoOpen(lastAt: 15), isNull, reason: 'within the gap');
      expect(autoOpen(lastAt: 10)?.slug, daily.slug,
          reason: 'the gap passed');
    });

    test('the viewer state: on, back, pause, players and the end',
        (app) async {
      final shownSlides = <String>[];
      final completed = <String>[];
      var finished = false;
      final controller = StoryViewerController(
        stories: [
          story(StoryFixtures.verse(base())),
          story(StoryFixtures.teaser(base())),
        ],
        onSlideShown: (story, slide) => shownSlides.add(slide.id),
        onStoryCompleted: (story) => completed.add(story.slug),
        onFinished: () => finished = true,
      )..start();
      expect(shownSlides, ['401']);
      controller.tick(const Duration(seconds: 2));
      expect(controller.progress, closeTo(0.5, 0.01));
      controller.pause(StoryPause.hold);
      controller.tick(const Duration(seconds: 2));
      expect(controller.progress, closeTo(0.5, 0.01),
          reason: 'holding stops the timer');
      controller.resume(StoryPause.hold);
      controller.tick(const Duration(seconds: 2));
      expect(controller.slideIndex, 1, reason: 'the slide ran out');
      expect(controller.barProgress(0), 1);
      controller.previous();
      expect(controller.slideIndex, 0);
      controller.next();
      controller.next();
      expect(completed, [StoryFixtures.verseSlug]);
      expect(controller.story.slug, StoryFixtures.teaserSlug);
      controller.tick(const Duration(seconds: 10));
      expect(controller.slideIndex, 0,
          reason: 'a video sets its own pace, not the timer');
      controller.playerProgress(
          const Duration(seconds: 1), const Duration(seconds: 4));
      expect(controller.progress, closeTo(0.25, 0.01));
      expect(controller.slideDuration, const Duration(seconds: 4));
      controller.slideEnded();
      expect(controller.slideIndex, 1);
      controller.previous();
      controller.previous();
      expect(controller.story.slug, StoryFixtures.verseSlug,
          reason: 'back from a first slide: the previous story');
      controller.showStory(1);
      controller.next();
      controller.next();
      expect(finished, isTrue, reason: 'the last story ended');
      expect(shownSlides, ['401', '402', '401', '402', '411', '412', '411',
          '401', '411', '412']);
      controller.dispose();
    });

    test('the CTA comes in after 4 s of play, or 30% of the slide sooner',
        (app) async {
      Duration ms(int n) => Duration(milliseconds: n);
      const six = Duration(seconds: 6);
      expect(StoryCtaTiming.showAt(six), ms(1800));
      expect(StoryCtaTiming.showAt(const Duration(seconds: 10)), ms(3000));
      expect(StoryCtaTiming.showAt(ms(14500)), ms(4000));
      expect(StoryCtaTiming.showAt(const Duration(seconds: 60)), ms(4000));
      expect(StoryCtaTiming.phaseAt(ms(1799), six), StoryCtaPhase.hidden);
      expect(StoryCtaTiming.phaseAt(ms(1800), six), StoryCtaPhase.shown);
      expect(StoryCtaTiming.phaseAt(ms(2799), six), StoryCtaPhase.shown);
      expect(StoryCtaTiming.phaseAt(ms(2800), six), StoryCtaPhase.filled,
          reason: 'its colour a second after it comes in');

      final controller = StoryViewerController(stories: [
        story(StoryFixtures.verse(base())),
        story(StoryFixtures.teaser(base())),
      ])
        ..start();
      // A 4 s picture: in at 1.2 s of play, its colour at 2.2 s.
      controller.tick(ms(1000));
      expect(controller.ctaPhase, StoryCtaPhase.hidden);
      controller.pause(StoryPause.hold);
      controller.tick(ms(2000));
      expect(controller.ctaPhase, StoryCtaPhase.hidden,
          reason: 'a hold stops the count');
      controller.resume(StoryPause.hold);
      controller.tick(ms(300));
      expect(controller.ctaPhase, StoryCtaPhase.shown);
      controller.tick(ms(1000));
      expect(controller.ctaPhase, StoryCtaPhase.filled);
      controller.next();
      expect(controller.ctaPhase, StoryCtaPhase.hidden,
          reason: 'each slide counts afresh');

      // A 3 s video counts its own position: in at 0.9 s.
      controller.showStory(1);
      controller.tick(const Duration(seconds: 10));
      expect(controller.ctaPhase, StoryCtaPhase.hidden,
          reason: 'the timer doesn\'t count for a video');
      controller.playerProgress(ms(800), const Duration(seconds: 3));
      expect(controller.ctaPhase, StoryCtaPhase.hidden);
      controller.playerProgress(ms(950), const Duration(seconds: 3));
      expect(controller.ctaPhase, StoryCtaPhase.shown);
      controller.playerProgress(ms(500), const Duration(seconds: 3));
      expect(controller.ctaPhase, StoryCtaPhase.shown,
          reason: 'a seek back doesn\'t hide it again');
      controller.dispose();
    });

    test('the CTA routing: what each target does, and the app link order',
        (app) async {
      StoryCtaTarget target(Map<String, Object?> json) =>
          StoryCtaTarget.fromJson(json)!;
      expect(
          StoryCtaRouter.plan(
              target({'type': 'url', 'url': 'https://radiocrestin.ro'})),
          StoryCtaPlan.leaveApp);
      expect(
          StoryCtaRouter.plan(target(
              {'type': 'in_app', 'route': 'station', 'slug': 'e2e-alpha'})),
          StoryCtaPlan.closeThenOpen);
      expect(
          StoryCtaRouter.plan(target({'type': 'in_app', 'route': 'share'})),
          StoryCtaPlan.sheet);
      expect(
          StoryCtaRouter.plan(
              target({'type': 'story', 'story_slug': 'other'})),
          StoryCtaPlan.showStory);

      final youtube = target({
        'type': 'app_link',
        'app_url': StoryFixtures.youtubeUrl,
        'fallback_url': StoryFixtures.youtubeUrl,
      });
      expect(
          StoryCtaRouter.appLinkAttempts(youtube)
              .map((a) => '${a.$1} ${a.$2.name}'),
          [
            '${StoryFixtures.youtubeUrl} externalNonBrowserApplication',
            '${StoryFixtures.youtubeUrl} externalApplication',
          ],
          reason: 'the app if installed, else the browser');
      final spotify = target({
        'type': 'app_link',
        'app_url': 'spotify:track:1',
        'fallback_url': 'https://open.spotify.com/track/1',
      });
      expect(
          StoryCtaRouter.appLinkAttempts(spotify)
              .map((a) => '${a.$1} ${a.$2.name}'),
          [
            'spotify:track:1 externalApplication',
            'https://open.spotify.com/track/1 externalApplication',
          ]);
      expect(StoryCtaRouter.appLink('javascript:alert(1)'), isNull);
      expect(StoryCtaRouter.appLink('intent://x#Intent;end'), isNull);

      final unknown = StoryCtaTarget.fromJson({
        'type': 'in_app',
        'route': 'radio-quiz',
        'fallback_url': 'https://radiocrestin.ro/quiz',
      });
      expect(unknown?.type, StoryCtaTargetType.url,
          reason: 'an unknown route opens its fallback');
      expect(unknown?.url, 'https://radiocrestin.ro/quiz');
      expect(
          StoryCta.fromJson({
            'style': 'swipe_up',
            'label': 'x',
            'target': {'type': 'hologram'},
          }),
          isNull,
          reason: 'an unknown target without a fallback hides the CTA');
    });

    test('a story link opens the story; station links still play stations',
        (app) async {
      const slug = 'concert-craciun-2026';
      for (final link in [
        'https://www.radiocrestin.ro/story/$slug/',
        'https://www.radiocrestin.ro/story/$slug',
        'https://radiocrestin.ro/story/$slug/?utm_source=whatsapp',
        'radiocrestin://story/$slug',
        'radiocrestin:///story/$slug',
      ]) {
        final uri = Uri.parse(link);
        expect(storySlugFromUri(uri), slug, reason: link);
        expect(Utils.stationSlugFromUri(uri), '',
            reason: '$link names no station');
      }
      for (final (link, station) in [
        ('radiocrestin://radio-vocea-evangheliei', 'radio-vocea-evangheliei'),
        ('https://www.radiocrestin.ro/radio-vocea-evangheliei',
            'radio-vocea-evangheliei'),
        ('https://share.radiocrestin.ro/story-de-seara', 'story-de-seara'),
      ]) {
        final uri = Uri.parse(link);
        expect(storySlugFromUri(uri), isNull, reason: link);
        expect(Utils.stationSlugFromUri(uri), station, reason: link);
      }
      for (final link in [
        'https://www.radiocrestin.ro/story/',
        'radiocrestin://story',
        'https://www.radiocrestin.ro/story/<script>/',
      ]) {
        expect(storySlugFromUri(Uri.parse(link)), isNull, reason: link);
      }
    });

    storyTest(
        'a story a link names but the list lacks is fetched by its slug',
        (app) async {
      server.stories.add(StoryFixtures.verse(base()));
      // Not in the list this device kept: only the single-story endpoint.
      final story = await app.stories.find(StoryFixtures.verseSlug);
      expect(story?.title, StoryFixtures.verseTitle);
      expect(await app.stories.find('e2e-gone'), isNull);
    });

    test('the new keys: comments, author, caption, CTA colours; counts',
        (app) async {
      final plain = story(StoryFixtures.verse(base()));
      expect(plain.comments.enabled, isFalse,
          reason: 'comments are off unless the admin turns them on');
      expect(story({
        ...StoryFixtures.verse(base()),
        'comments': {'enabled': false, 'placeholder': 'x', 'count': 3},
      }).comments.enabled, isFalse);
      expect(plain.author, isNull);
      final full = story({
        ...StoryFixtures.verse(base(), comments: true),
        'author': {'name': 'Radio Vocea Evangheliei', 'avatar_url': null},
      });
      expect(full.comments.enabled, isTrue);
      expect(full.comments.hint, StoryFixtures.commentPlaceholder);
      expect(story({
        ...StoryFixtures.verse(base()),
        'comments': {'enabled': true, 'placeholder': null, 'count': 12},
      }).comments.hint, StoryComments.defaultPlaceholder);
      expect(StoryComments.defaultPlaceholder, contains('public'),
          reason: 'the field says the comment is public');
      expect(full.author?.name, 'Radio Vocea Evangheliei');
      expect(full.slides.first.caption, StoryFixtures.caption);
      final cta = StoryCta.fromJson({
        'style': 'button',
        'label': 'Vezi',
        'color': '#2D5BFF',
        'text_color': '#FFFFFF',
        'target': {'type': 'url', 'url': 'https://radiocrestin.ro'},
      });
      expect(cta?.color, const Color(0xFF2D5BFF));
      expect(formatStoryCount(2229), '2.229');
      expect(formatStoryCount(152340), '152.340');
      expect(formatStoryCount(7), '7');
      final now = DateTime(2026, 11, 26, 12);
      expect(storyCommentAge(now.subtract(const Duration(seconds: 20)),
          now: now), 'acum');
      expect(storyCommentAge(now.subtract(const Duration(minutes: 5)),
          now: now), 'acum 5 min');
      expect(storyCommentAge(now.subtract(const Duration(hours: 3)),
          now: now), 'acum 3 h');
      expect(storyCommentAge(now.subtract(const Duration(days: 1)),
          now: now), 'ieri');
      expect(StoryComment.fromJson({'id': 7, 'text': 'Amin',
          'author_name': null, 'created_at': '2026-11-26T10:00:00Z'})
          ?.authorName, StoryComment.anonymousName);
      expect(StoryComment.fromJson({'id': 8, 'text': 'Amin',
          'author_name': 'Ana', 'author_avatar_url': 'https://x/a.webp'})
          ?.authorAvatarUrl, 'https://x/a.webp');
      final profile = StoryCommentAccess.fromJson({
        'can_comment': true,
        'profile': {'name': 'Ana', 'avatar_url': null},
      });
      expect(profile.canComment, isTrue);
      expect(profile.profile?.name, 'Ana');
      expect(StoryCommentAccess.fromJson({'can_comment': false}).canComment,
          isFalse, reason: 'only profiles comment, and this phone has none');
      expect(StoryCommentAccess.fromJson({}).canComment, isTrue,
          reason: 'an API before profiles lets everyone comment');
    });

    storyTest(
        'a phone with a profile gets the comment field, told it is public '
        'and as whom; it holds the story, posts as the profile, and lists '
        'it with the others, with their pictures', (app) async {
      server
        ..stories.add(StoryFixtures.verse(base(), comments: true))
        ..storyCommentProfile = {
          'name': 'Ana',
          'avatar_url': '${base()}/images/profile-ana.png',
        }
        ..storyComments[StoryFixtures.verseSlug] = [
          {
            'id': 1,
            'author_name': 'Maria',
            'text': 'Ce verset frumos!',
            'created_at': DateTime.now().toUtc().toIso8601String(),
            'device_id': 'someone-else',
          },
        ];
      await app.coldStartStories();
      await app.tapStoryBubble(StoryFixtures.verseSlug);
      final viewer = await app.waitForStory(StoryFixtures.verseSlug);
      await app.waitFor(() => app.findsKey('story-comment-field'),
          reason: 'the field, once the API says this phone may comment');
      await app.pumpFor(StoryCtaReveal.riseDuration);
      // The field lies over its hint: it is there, not hit-testable.
      expect(find.text(StoryFixtures.commentPlaceholder), findsOneWidget,
          reason: 'the admin\'s placeholder');
      expect(app.showsText(StoryFixtures.caption), isTrue,
          reason: 'the slide\'s caption');
      final field = find.byKey(const ValueKey('story-comment-field'));
      await app.tester.tap(field.hitTestable());
      await app.pumpFor(const Duration(milliseconds: 500));
      expect(viewer.controller.pauses, contains(StoryPause.comment),
          reason: 'the story waits while the listener writes');
      await app.waitFor(
          () => find
              .byKey(const ValueKey('story-comment-public'))
              .evaluate()
              .isNotEmpty,
          reason: 'it says the comment is public, and as whom');
      expect(
          find.descendant(
              of: find.byKey(const ValueKey('story-comment-public')),
              matching: find.byType(StoryAvatar)),
          findsOneWidget,
          reason: 'with the profile\'s picture');
      expect(find.textContaining('Ana'), findsWidgets,
          reason: 'and its name');

      final held = viewer.controller.progress;
      await app.tester.enterText(field, 'Vă mulțumim!');
      await app.pumpFor(const Duration(seconds: 2));
      expect(viewer.controller.progress, closeTo(held, 0.02));
      await app.tapKey('story-comment-send');
      await app.waitFor(() => server.postedComments.isNotEmpty,
          reason: 'the comment to reach the API');
      final posted = server.postedComments.single;
      expect(posted['text'], 'Vă mulțumim!');
      expect(posted.containsKey('author_name'), isFalse,
          reason: 'the profile signs it, not a name the app sends');
      expect(posted['slide'], 401);
      await app.waitFor(() => app.showsText('Comentariu publicat'),
          reason: 'the listener told it is published');
      expect(app.findsKey('story-comments'), isTrue);
      expect(find.descendant(
              of: find.byKey(const ValueKey('story-comments')),
              matching: find.text('2')),
          findsOneWidget,
          reason: 'Maria\'s and ours: the count goes up at once');

      await app.tapKey('story-comments');
      await app.waitFor(() => app.showsText('Ce verset frumos!'),
          reason: 'the comments sheet with the others\' comments');
      expect(app.showsText('Vă mulțumim!'), isTrue, reason: 'and ours');
      expect(viewer.controller.pauses, contains(StoryPause.sheet),
          reason: 'the story waits under the sheet');
      final mine = server.storyComments[StoryFixtures.verseSlug]!.first['id'];
      // Maria has no picture: her initial; Ana's comment, her picture.
      expect(
          find.descendant(
              of: find.byKey(const ValueKey('story-comment-avatar-1')),
              matching: find.text('M')),
          findsOneWidget,
          reason: 'a profile without a picture shows its initial');
      expect(
          find.descendant(
              of: find.byKey(ValueKey('story-comment-avatar-$mine')),
              matching: find.byType(Image)),
          findsOneWidget,
          reason: 'our comment shows the profile\'s picture');
      expect(app.findsKey('story-comment-delete-1'), isFalse,
          reason: 'another listener\'s comment can\'t be deleted');
      await app.tapKey('story-comment-delete-$mine');
      await app.waitFor(() => !app.showsText('Vă mulțumim!'),
          reason: 'our own comment deleted');
      expect(server.storyComments[StoryFixtures.verseSlug], hasLength(1));
    });

    storyTest(
        'over the comments limit (429) the listener is told to try later, '
        'once, and keeps the text', (app) async {
      server
        ..stories.add(StoryFixtures.verse(base(), comments: true))
        ..storyCommentProfile = {'name': 'Ana', 'avatar_url': null}
        ..storyCommentsLimited = true;
      await app.coldStartStories();
      await app.tapStoryBubble(StoryFixtures.verseSlug);
      await app.waitForStory(StoryFixtures.verseSlug);
      await app.waitFor(() => app.findsKey('story-comment-field'),
          reason: 'the field for a profile');
      await app.pumpFor(StoryCtaReveal.riseDuration);
      final field = find.byKey(const ValueKey('story-comment-field'));
      await app.tester.tap(field.hitTestable());
      await app.tester.enterText(field, 'Încă un comentariu');
      await app.pumpFor(const Duration(milliseconds: 500));
      await app.tapKey('story-comment-send');
      await app.waitFor(
          () => find
              .textContaining('Ai trimis multe comentarii')
              .evaluate()
              .isNotEmpty,
          reason: 'the listener told to try again later');
      await app.pumpFor(const Duration(seconds: 2));
      expect(server.postedComments, hasLength(1), reason: 'never retried');
      expect(find.text('Încă un comentariu'), findsOneWidget,
          reason: 'the text stays to send later');
    });

    storyTest(
        'only profiles comment: a phone without one reads the comments, '
        'with no field to write', (app) async {
      server
        ..stories.add(StoryFixtures.verse(base(), comments: true))
        ..storyComments[StoryFixtures.verseSlug] = [
          {
            'id': 1,
            'author_name': 'Maria',
            'text': 'Ce verset frumos!',
            'created_at': DateTime.now().toUtc().toIso8601String(),
            'device_id': 'someone-else',
          },
        ];
      await app.coldStartStories();
      await app.tapStoryBubble(StoryFixtures.verseSlug);
      await app.waitForStory(StoryFixtures.verseSlug);
      await app.waitFor(
          () =>
              app.stories.commentAccess.value[StoryFixtures.verseSlug] !=
              null,
          reason: 'the API to say whether this phone may comment');
      await app.pumpFor(const Duration(milliseconds: 500));
      expect(app.findsKey('story-comment-field'), isFalse,
          reason: 'no profile: no field');
      await app.tapKey('story-comments');
      await app.waitFor(() => app.showsText('Ce verset frumos!'),
          reason: 'the comments, to read');
      expect(app.findsKey('story-comment-field'), isFalse,
          reason: 'no field in the sheet either');
    });

    storyTest('comments are off by default: no field, no comments button',
        (app) async {
      server.stories.add(StoryFixtures.verse(base()));
      await app.coldStartStories();
      await app.tapStoryBubble(StoryFixtures.verseSlug);
      await app.waitForStory(StoryFixtures.verseSlug);
      expect(app.findsKey('story-comment-field'), isFalse);
      expect(app.findsKey('story-comments'), isFalse);
    });

    storyTest(
        'the bar shows new stories first with a coloured ring, and a '
        'story once seen after them, grey', (app) async {
      server.stories
        ..add(StoryFixtures.verse(base()))
        ..add(StoryFixtures.teaser(base()));
      await app.coldStartStories();
      await app.waitFor(
          () => app.findsKey('story-bubble-${StoryFixtures.verseSlug}'),
          reason: 'the bubbles on Home');
      expect(app.storyBar,
          ['${StoryFixtures.verseSlug}*', '${StoryFixtures.teaserSlug}*']);

      // The viewer grows out of the tapped bubble, as on Instagram (its
      // frames can't be timed here: a debug build's first frame of the
      // viewer comes after the 300 ms the zoom takes).
      await app.tapStoryBubble(StoryFixtures.verseSlug);
      final route = <String>[];
      find.byType(StoryViewerPage).evaluate().first.visitAncestorElements((e) {
        route.add(e.widget.runtimeType.toString());
        return route.length < 12;
      });
      expect(route, contains('_GrowFromBubble'),
          reason: 'opened growing out of the bubble: ${route.join(' < ')}');
      await app.waitForStory(StoryFixtures.verseSlug);
      app.storyViewer!.controller.next();
      await app.waitForStory(StoryFixtures.verseSlug);
      await app.tapKey('story-close');
      await app.waitFor(() => app.storyViewer == null,
          reason: 'the viewer to close');
      expect(app.storyBar,
          ['${StoryFixtures.teaserSlug}*', StoryFixtures.verseSlug],
          reason: 'the seen story goes after the new one, without its '
              'ring; ${app.describeStories()}');
      await app.waitFor(
          () => server.storyEventsOf('slide_view').length >= 2,
          reason: 'the seen slides to reach the API');
      expect(server.storyEventsOf('view').single['story'],
          StoryFixtures.verseSlug);
    });

    storyTest(
        'a tap goes on or back, holding pauses, and the last slide '
        'closes the viewer', (app) async {
      server.stories.add(StoryFixtures.verse(base()));
      await app.coldStartStories();
      await app.tapStoryBubble(StoryFixtures.verseSlug);
      final viewer = await app.waitForStory(StoryFixtures.verseSlug);
      final size = app.tester.view.physicalSize / app.tester.view.devicePixelRatio;
      await app.tester.tapAt(Offset(size.width * 0.8, size.height / 2));
      await app.pumpFor(const Duration(milliseconds: 400));
      expect(viewer.controller.slideIndex, 1, reason: 'right: on');
      await app.tester.tapAt(Offset(size.width * 0.15, size.height / 2));
      await app.pumpFor(const Duration(milliseconds: 400));
      expect(viewer.controller.slideIndex, 0, reason: 'left: back');

      final hold = await app.tester
          .startGesture(Offset(size.width / 2, size.height / 2));
      await app.pumpFor(const Duration(milliseconds: 800));
      final held = viewer.controller.progress;
      await app.pumpFor(const Duration(seconds: 2));
      expect(viewer.controller.progress, closeTo(held, 0.02),
          reason: 'holding pauses; ${app.describeStories()}');
      expect(viewer.controller.pauses, contains(StoryPause.hold));
      await hold.up();
      await app.pumpFor(const Duration(milliseconds: 600));
      expect(viewer.controller.progress, greaterThan(held),
          reason: 'letting go goes on');

      await app.waitFor(() => app.storyViewer == null,
          reason: 'the viewer to close after the last slide',
          timeout: const Duration(seconds: 15));
      await app.waitFor(() => server.storyEventsOf('complete').isNotEmpty,
          reason: 'the completion to reach the API');
    });

    storyTest(
        'a swipe to the left turns to the next story, to the right back',
        (app) async {
      server.stories
        ..add(StoryFixtures.verse(base(), comments: true))
        ..add(StoryFixtures.teaser(base()));
      await app.coldStartStories();
      await app.tapStoryBubble(StoryFixtures.verseSlug);
      final viewer = await app.waitForStory(StoryFixtures.verseSlug);
      final size =
          app.tester.view.physicalSize / app.tester.view.devicePixelRatio;

      // Halfway, the story turns as the outside of a cube does, as on
      // Instagram: the edge it shares with the next one comes nearer
      // (taller) and its far side falls away (shorter).
      final slide = find.byKey(ValueKey('story-slide-'
          '${StoryFixtures.verseSlug}-${viewer.controller.slide.id}'));
      final before = app.tester.element(slide);
      final turn = await app.tester
          .startGesture(Offset(size.width * 0.9, size.height / 2));
      Future<void> move() async {
        for (var i = 0; i < 10; i++) {
          await turn.moveBy(Offset(-size.width * 0.04, 0));
          await app.tester.pump(const Duration(milliseconds: 16));
        }
      }

      await move();
      final farSide = app.tester.getBottomLeft(slide).dy -
          app.tester.getTopLeft(slide).dy;
      final sharedEdge = app.tester.getBottomRight(slide).dy -
          app.tester.getTopRight(slide).dy;
      expect(sharedEdge, greaterThan(farSide * 1.05),
          reason: 'the shared edge ($sharedEdge) nearer than the far side '
              '($farSide)');
      expect(app.tester.element(slide), same(before),
          reason: 'the slide turns without starting again');
      expect(viewer.controller.pauses, contains(StoryPause.turn),
          reason: 'the story waits while the finger turns it');
      final held = viewer.controller.progress;
      await app.pumpFor(const Duration(seconds: 1));
      expect(viewer.controller.progress, held);
      await move();
      await turn.up();
      await app.pumpFor(const Duration(seconds: 1));
      expect(viewer.controller.pauses, isNot(contains(StoryPause.turn)),
          reason: 'the next story runs once turned');
      expect(viewer.controller.story.slug, StoryFixtures.teaserSlug,
          reason: 'left: the next story; ${app.describeStories()}');
      await app.tester.timedDragFrom(Offset(size.width * 0.1, size.height / 2),
          Offset(size.width * 0.85, 0), const Duration(milliseconds: 800));
      await app.pumpFor(const Duration(seconds: 1));
      expect(viewer.controller.story.slug, StoryFixtures.verseSlug,
          reason: 'right: back; ${app.describeStories()}');
    });

    storyTest('a swipe down closes the viewer', (app) async {
      server.stories.add(StoryFixtures.verse(base()));
      await app.coldStartStories();
      await app.tapStoryBubble(StoryFixtures.verseSlug);
      await app.waitForStory(StoryFixtures.verseSlug);
      final size = app.tester.view.physicalSize / app.tester.view.devicePixelRatio;
      await app.tester.timedDragFrom(Offset(size.width / 2, size.height / 3),
          const Offset(0, 300), const Duration(milliseconds: 300));
      await app.waitFor(() => app.storyViewer == null,
          reason: 'the viewer to close');
    });

    storyTest(
        'a like shows at once and reaches the API; tapping again takes '
        'it back', (app) async {
      server.stories.add(StoryFixtures.verse(base(), likeCount: 4));
      await app.coldStartStories();
      await app.tapStoryBubble(StoryFixtures.verseSlug);
      final viewer = await app.waitForStory(StoryFixtures.verseSlug);
      final like = 'story-like-${StoryFixtures.verseSlug}';
      await app.tapKey(like);
      expect(app.stories.isLiked(StoryFixtures.verseSlug), isTrue);
      expect(app.findsKey('story-likes-5'), isTrue,
          reason: 'the count under the heart goes up at once');
      await app.waitFor(
          () => server.storyLikes.contains(StoryFixtures.verseSlug),
          reason: 'the like to reach the API');
      viewer.controller.pause(StoryPause.hold);
      await app.tapKey(like);
      expect(app.stories.isLiked(StoryFixtures.verseSlug), isFalse);
      await app.waitFor(
          () => !server.storyLikes.contains(StoryFixtures.verseSlug),
          reason: 'the unlike to reach the API');
    });

    storyTest(
        'a teaser video plays after its poster and quiets the radio; '
        'swiping up opens YouTube, on the web without the app', (app) async {
      final since = await app.tapStation(Stations.alpha);
      await app.expectPlaying(Stations.alpha, since: since);
      server.stories.add(StoryFixtures.teaser(base()));
      await app.coldStartStories();
      await app.tapStoryBubble(StoryFixtures.teaserSlug);
      final viewer = await app.waitForStory(StoryFixtures.teaserSlug);
      await app.waitFor(() => viewer.controller.progress > 0.1,
          reason: 'the video to play and fill its bar; '
              '${app.describeStories()}');
      await app.waitFor(() => app.audio.player.volume < 0.05,
          reason: 'the radio to step back under the video\'s sound');
      await app.waitFor(
          () => viewer.controller.ctaPhase != StoryCtaPhase.hidden,
          reason: 'the CTA to come in at 30% of the video; '
              '${app.describeStories()}');
      await app.pumpFor(StoryCtaReveal.riseDuration);
      expect(app.showsText(StoryFixtures.teaserCta), isTrue,
          reason: 'the CTA button');
      expect(app.findsKey('story-swipe-up'), isTrue,
          reason: 'the swipe-up hint');
      final hint =
          app.tester.getCenter(find.byKey(const ValueKey('story-swipe-up')));
      final screen =
          app.tester.view.physicalSize / app.tester.view.devicePixelRatio;
      expect(hint.dx, closeTo(screen.width / 2, 6),
          reason: 'the swipe-up hint in the middle');

      final launcher = RecordingLauncher()..appInstalled = false;
      final systemLauncher = UrlLauncherPlatform.instance;
      UrlLauncherPlatform.instance = launcher;
      try {
        final size =
            app.tester.view.physicalSize / app.tester.view.devicePixelRatio;
        await app.tester.timedDragFrom(
            Offset(size.width / 2, size.height * 0.6),
            const Offset(0, -300),
            const Duration(milliseconds: 300));
        await app.waitFor(() => launcher.launches.length >= 2,
            reason: 'YouTube to open, then the web');
        expect(launcher.launches.map((l) => '${l.url} ${l.mode.name}'), [
          '${StoryFixtures.youtubeUrl} externalNonBrowserApplication',
          '${StoryFixtures.youtubeUrl} externalApplication',
        ]);
      } finally {
        UrlLauncherPlatform.instance = systemLauncher;
      }
      expect(viewer.controller.pauses, contains(StoryPause.cta),
          reason: 'the story waits while YouTube is open');
      await app.waitFor(
          () => server.storyEventsOf('cta_click').isNotEmpty,
          reason: 'the CTA tap to reach the API');
      expect(server.storyEventsOf('cta_click').single['target'], 'swipe_up');

      // YouTube takes the screen: the video waits where it was, and goes on
      // from there on the way back.
      final left = viewer.controller.progress;
      app.goToBackground();
      await Future<void>.delayed(const Duration(seconds: 3));
      await app.comeBack();
      expect(viewer.controller.progress, closeTo(left, 0.1),
          reason: 'the video waited; ${app.describeStories()}');
      await app.waitFor(
          () =>
              !viewer.controller.isPaused &&
              viewer.controller.progress > left + 0.05,
          reason: 'the video to go on from where it was; '
              '${app.describeStories()}');

      await app.closeStoryViewer();
      await app.waitFor(() => app.audio.player.volume > 0.95,
          reason: 'the radio back at its volume');
      await app.expectAudioAdvances(const Duration(seconds: 3));
    });

    storyTest(
        'the CTA button to a station closes the viewer and plays it',
        (app) async {
      server.stories.add(StoryFixtures.verse(base()));
      await app.coldStartStories();
      await app.tapStoryBubble(StoryFixtures.verseSlug);
      final viewer = await app.waitForStory(StoryFixtures.verseSlug);
      viewer.controller.next();
      await app.waitForStory(StoryFixtures.verseSlug);
      // The bar comes in after 30% of the 4 s slide's play, its colour a
      // second later.
      expect(app.showsText(StoryFixtures.stationCta), isFalse,
          reason: 'the CTA waits for its time; ${app.describeStories()}');
      expect(app.findsKey('story-swipe-up'), isFalse);
      await app.waitFor(
          () => viewer.controller.ctaPhase == StoryCtaPhase.filled,
          reason: 'the CTA to come in; ${app.describeStories()}');
      await app.pumpFor(StoryCtaBar.fillDuration);
      expect(find.text(StoryFixtures.stationCta), findsOneWidget,
          reason: 'the CTA bar; ${app.describeStories()}');
      final since = DateTime.now();
      await app.tapText(StoryFixtures.stationCta);
      await app.waitFor(() => app.storyViewer == null,
          reason: 'the viewer to close');
      await app.expectPlaying(Stations.alpha, since: since);
    });

    storyTest(
        'an Instagram post shows in its embed; when the embed fails, its '
        'picture, author and caption, with Open in Instagram', (app) async {
      server.stories.add(StoryFixtures.instagram(base()));
      await app.coldStartStories();
      await app.tapStoryBubble(StoryFixtures.instagramSlug);
      await app.waitForStory(StoryFixtures.instagramSlug);
      expect(find.byKey(const ValueKey('story-instagram-embed')),
          findsOneWidget, reason: 'the embed loaded');
      await app.closeStoryViewer();

      server.stories
        ..clear()
        ..add(StoryFixtures.instagram(base(), loads: false));
      await _forgetStories(app);
      await app.tapStoryBubble(StoryFixtures.instagramSlug);
      final viewer = await app.waitForStory(StoryFixtures.instagramSlug);
      viewer.controller.pause(StoryPause.hold);
      await app.pumpFor(const Duration(milliseconds: 300));
      viewer.controller.resume(StoryPause.hold);
      await app.waitFor(() => app.showsText('@radiocrestin'),
          reason: 'the author, from the stored details');
      expect(app.showsText(StoryFixtures.instagramCaption), isTrue);
      final launcher = RecordingLauncher();
      final systemLauncher = UrlLauncherPlatform.instance;
      UrlLauncherPlatform.instance = launcher;
      try {
        await app.waitFor(
            () => viewer.controller.ctaPhase != StoryCtaPhase.hidden,
            reason: 'Open in Instagram to come in at 30% of the slide; '
                '${app.describeStories()}');
        await app.pumpFor(StoryCtaReveal.riseDuration);
        await app.tapText('Deschide în Instagram');
        await app.waitFor(() => launcher.launches.isNotEmpty,
            reason: 'Instagram to open');
        expect(launcher.launches.first.url, StoryFixtures.instagramUrl);
        expect(launcher.launches.first.mode,
            PreferredLaunchMode.externalNonBrowserApplication,
            reason: 'the Instagram app, when installed');
      } finally {
        UrlLauncherPlatform.instance = systemLauncher;
      }
    });

    storyTest(
        'a due story opens by itself once per app open, takes turns with '
        'the cards, comes back after its actions and leaves after max '
        'shows', (app) async {
      server.stories
          .add(StoryFixtures.autoOpen(base(), everyActions: 2, maxShows: 2));
      await app.coldStartStories();
      await app.waitForStory(StoryFixtures.autoSlug);
      await app.waitFor(() => server.storyEventsOf('auto_open').isNotEmpty,
          reason: 'the auto-open to reach the API');
      await app.closeStoryViewer();

      Future<bool> opensAtLaunch() async {
        await app.coldStartStories();
        await app.pumpFor(const Duration(seconds: 3));
        final opened = app.storyViewer != null;
        await app.closeStoryViewer();
        return opened;
      }

      // One action since its show (this app open): not due yet.
      expect(await opensAtLaunch(), isFalse, reason: 'one action since');
      // Due now, but a card would be next: the cards' gap holds it.
      expect(await opensAtLaunch(), isFalse,
          reason: 'the home cards\' gap since it closed');
      await _countReviewActions(HomePromoSlot.gapActions);
      expect(await opensAtLaunch(), isTrue,
          reason: 'due again, the gap passed; ${app.describeStories()}');
      await app.coldStartStories();
      expect(app.storyBar, isEmpty,
          reason: 'two shows: it left the bar');
    });

    storyTest('the viewer works sideways, on a phone held landscape',
        (app) async {
      // Its tallest bottom: the CTA bar, the caption and the comment field.
      server
        ..stories.add(StoryFixtures.verse(base(), comments: true))
        ..storyCommentProfile = {'name': 'Ana', 'avatar_url': null};
      await app.coldStartStories();
      await app.tapStoryBubble(StoryFixtures.verseSlug);
      final view = app.tester.view;
      final upright = view.physicalSize;
      view.physicalSize = Size(upright.height, upright.width);
      try {
        await app.waitForStory(StoryFixtures.verseSlug);
        await app.pumpFor(const Duration(seconds: 1));
        expect(app.findsKey('story-close'), isTrue);
        expect(app.findsKey('story-like-${StoryFixtures.verseSlug}'), isTrue);
        app.storyViewer!.controller.next();
        await app.waitForStory(StoryFixtures.verseSlug);
        await app.waitFor(
            () => app.storyViewer!.controller.ctaPhase !=
                StoryCtaPhase.hidden,
            reason: 'the CTA to come in');
        await app.pumpFor(StoryCtaReveal.riseDuration);
        expect(app.findsKey('story-comment-field'), isTrue);
        expect(app.showsText(StoryFixtures.stationCta), isTrue);
        expect(app.tester.takeException(), isNull, reason: 'no overflow');
      } finally {
        view.physicalSize = upright;
        await app.pumpFor(const Duration(milliseconds: 500));
      }
    });
  });

  group('Settings', () {
    test("the contact button opens the website's contact page, with the "
        "app's details", (app) async {
      final launcher = RecordingLauncher();
      final systemLauncher = UrlLauncherPlatform.instance;
      UrlLauncherPlatform.instance = launcher;
      try {
        await app.openSettings();
        await app.tapSetting('Contactează-ne');
        await app.waitFor(() => launcher.launches.isNotEmpty,
            reason: 'the contact page to open');
        final page = Uri.parse(launcher.launches.single.url);
        expect(page.host, 'www.radiocrestin.ro');
        expect(page.path, '/contact/');
        expect(page.queryParameters['source'], 'app');
        expect(page.queryParameters['platform'],
            Platform.isIOS ? 'ios' : 'android');
        expect(page.queryParameters['app_version'], isNotEmpty);
        expect(launcher.launches.single.mode,
            PreferredLaunchMode.externalApplication);
      } finally {
        UrlLauncherPlatform.instance = systemLauncher;
      }
    });
  });

  group('Posturi afișate', () {
    Finder pickerRow(FakeStation station) =>
        find.byKey(ValueKey(station.slug));

    Future<void> openStationFilter(RadioApp app) async {
      await app.openSettings();
      await app.tapSetting('Posturi afișate');
      await app.waitFor(() => find.byType(StationFilterPage).evaluate().isNotEmpty,
          reason: '"Posturi afișate" to open');
    }

    /// Flips [station]'s switch in the picker, which shows it or leaves it
    /// out.
    Future<void> flip(RadioApp app, FakeStation station) async {
      await app.tester.scrollUntilVisible(pickerRow(station), 200,
          scrollable: find
              .descendant(
                  of: find.byType(StationFilterPage),
                  matching: find.byType(Scrollable))
              .first);
      await app.tester.ensureVisible(pickerRow(station));
      await app.pumpFor(const Duration(milliseconds: 400));
      await app.tester.tap(find
          .descendant(of: pickerRow(station), matching: find.byType(Switch))
          .hitTestable());
      await app.pumpFor(const Duration(milliseconds: 600));
    }

    /// Back from the picker and Settings to the station list.
    Future<void> backHome(RadioApp app) async {
      for (var page = 0; page < 2; page++) {
        await app.tester.binding.handlePopRoute();
        await app.pumpFor(const Duration(seconds: 1));
      }
      await app.waitFor(() => find.byType(SettingsPage).evaluate().isEmpty,
          reason: 'Settings to close');
    }

    test(
        '"Ascunde unele" takes a station out of every list, Favorite '
        'included; it keeps playing and stays a favorite', (app) async {
      final data = app.audio.stationDataService;
      final beta = data.stations.value
          .firstWhere((s) => s.slug == Stations.beta.slug);
      // Played first: a new favorite's row grows in above the others.
      final since = await app.tapStation(Stations.beta);
      await app.expectPlaying(Stations.beta, since: since);
      await app.audio.setStationIsFavorite(beta, true);
      try {
        await openStationFilter(app);
        await app.tapText('Ascunde unele');
        await flip(app, Stations.beta);
        expect(data.hiddenStationSlugs.value, [Stations.beta.slug]);
        await backHome(app);

        final listed = await app.listedStationSlugs();
        expect(listed, isNot(contains(Stations.beta.slug)),
            reason: 'Beta left the list and Favorite; ${app.describe()}');
        expect(listed, contains(Stations.alpha.slug));
        expect(data.favoriteStationSlugs.value, contains(Stations.beta.slug),
            reason: 'Beta stays a favorite, out of sight');
        await app.expectPlaying(Stations.beta, since: since,
            listenFor: const Duration(seconds: 2));
        final next = data.getNextStation(Stations.beta.slug);
        expect(next?.slug, isNot(Stations.beta.slug),
            reason: 'next steps on from the hidden station');

        await openStationFilter(app);
        await app.tapText('Toate');
        await backHome(app);
        expect(await app.listedStationSlugs(), contains(Stations.beta.slug),
            reason: '"Toate" lists Beta again, back in Favorite');
        expect(
            data.favoritesIn(data.filteredStations.value).map((s) => s.slug),
            contains(Stations.beta.slug));
      } finally {
        await app.audio.setStationIsFavorite(beta, false);
      }
    });

    test(
        '"Doar unele" shows all stations until some are chosen, then only '
        'those; next steps among them', (app) async {
      final data = app.audio.stationDataService;
      await openStationFilter(app);
      await app.tapText('Doar unele');
      expect(app.showsText('Niciun post ales încă, așa că se văd toate. '
              'Pornește posturile pe care vrei să le vezi.'),
          isTrue,
          reason: 'an empty choice says that every station shows');
      expect(data.visibleStations.length, data.stations.value.length);

      await flip(app, Stations.alpha);
      await flip(app, Stations.gamma);
      await backHome(app);

      final listed = await app.listedStationSlugs();
      expect(
          listed.where((slug) => Stations.all.any((s) => s.slug == slug)),
          unorderedEquals([Stations.alpha.slug, Stations.gamma.slug]),
          reason: app.describe());

      final since = await app.tapStation(Stations.alpha);
      await app.expectPlaying(Stations.alpha, since: since);
      // Not awaited: it resolves when playback stops, and the reset after
      // the test cancels it.
      app.audio.skipToNext().ignore();
      await app.waitFor(
          () => app.audio.currentStation.valueOrNull?.slug ==
              Stations.gamma.slug,
          reason: 'next to play the only other station shown, Gamma');
    });
  });

  group('Aranjare și categorii', () {
    Finder settingsList() => find
        .descendant(
            of: find.byType(SettingsPage), matching: find.byType(Scrollable))
        .first;

    Future<void> closeSettings(RadioApp app, {int pages = 1}) async {
      for (var page = 0; page < pages; page++) {
        await app.tester.binding.handlePopRoute();
        await app.pumpFor(const Duration(seconds: 1));
      }
      await app.waitFor(() => find.byType(SettingsPage).evaluate().isEmpty,
          reason: 'Settings to close');
    }

    test('"Grilă" lays the stations out as tiles, which play', (app) async {
      await app.openSettings();
      await app.tester.scrollUntilVisible(find.text('Aranjare'), 200,
          scrollable: settingsList());
      await app.tester.ensureVisible(find.text('Aranjare'));
      await app.pumpFor(const Duration(milliseconds: 500));
      await app.tapText('Listă');
      await app.tester.tap(find.text('Grilă').last);
      await app.pumpFor(const Duration(seconds: 1));
      expect(app.audio.stationDataService.homeDisplay.value.layout,
          HomeLayout.grid);
      await closeSettings(app);

      expect(find.byType(SliverGrid), findsWidgets,
          reason: 'the stations stand in a grid');
      final since = await app.tapStation(Stations.gamma);
      await app.expectPlaying(Stations.gamma, since: since);
    });

    test('"Doar Favorite" without a favorite says how to add one',
        (app) async {
      await app.openSettings();
      await app.tapSetting('Categorii');
      await app.waitFor(
          () => find.byType(HomeCategoriesPage).evaluate().isNotEmpty,
          reason: '"Categorii" to open');
      await app.tapText('Doar Favorite');
      await closeSettings(app, pages: 2);

      await app.waitFor(() => app.showsText('Niciun post la Favorite'),
          reason: 'the empty Favorite to say how to add one');
      expect(find.byKey(ValueKey('station-${Stations.alpha.slug}')),
          findsNothing,
          reason: 'only Favorite shows, and it is empty');
    });
  });

  group('Reviews', () {
    test("a review can leave an email for the station's reply, checked "
        'here and by the API', (app) async {
      await app.expectPlaying(Stations.alpha,
          since: await app.tapStation(Stations.alpha));
      await app.openFullPlayer();
      await app.tapSemanticsLabel('Îmi place');
      await app.waitFor(() => app.showsText(ReviewEmailCopy.label),
          reason: 'the review sheet to open with its email field');
      expect(app.showsText(ReviewEmailCopy.hint), isTrue);
      final email = find.byKey(const ValueKey('review-email'));

      // Not an address: the sheet says so under the field, sends nothing.
      await app.tester.enterText(email, 'ana@exemplu');
      await app.tester.pump();
      final sentBefore = app.server.reviews.length;
      await app.tapText('Trimite recenzia');
      expect(app.showsText(ReviewEmailCopy.invalid), isTrue);
      expect(app.server.reviews.length, sentBefore);

      // The API refuses it: its Romanian message under the field.
      app.server.refusedReviewEmails.add('ana@respins.ro');
      await app.tester.enterText(email, 'ana@respins.ro');
      await app.tester.pump();
      expect(app.showsText(ReviewEmailCopy.invalid), isFalse,
          reason: 'typing clears the error');
      await app.tapText('Trimite recenzia');
      await app.waitFor(
          () => app.showsText(FakeRadioServer.refusedEmailMessage),
          reason: "the API's refusal under the email field");
      expect(app.server.reviews.last['email'], 'ana@respins.ro');

      // A good one goes with the review, trimmed, and the sheet closes.
      await app.tester.enterText(email, ' ana@exemplu.ro ');
      await app.tester.pump();
      await app.tapText('Trimite recenzia');
      await app.waitFor(() => !app.showsText(ReviewEmailCopy.label),
          reason: 'the sheet to close once the review is sent');
      final sent = app.server.reviews.last;
      expect(sent['email'], 'ana@exemplu.ro');
      expect(sent['station_id'], Stations.alpha.id);
      expect(sent['stars'], 5);
    });

    test("the player's reviews list them a page at a time, the station's "
        'reply under its review', (app) async {
      const reply = 'Vă mulțumim!\nRevenim mâine <b>la 8</b>.';
      app.server.stationReviews[Stations.alpha.id] = [
        for (var i = 1; i <= 25; i++)
          {
            'id': 500 + i,
            'stars': i == 1 ? 5 : 4,
            'message': 'Recenzia $i',
            'created_at': DateTime.utc(2026, 12, 10, 9)
                .subtract(Duration(hours: i))
                .toIso8601String(),
            'station_reply': i == 1 ? reply : null,
            'station_reply_at': i == 1 ? '2026-12-10T12:00:00Z' : null,
          },
      ];
      await app.expectPlaying(Stations.alpha,
          since: await app.tapStation(Stations.alpha));
      await app.openFullPlayer();
      await app.tapText('Recenzii');
      await app.waitFor(() => app.showsText('Recenzia 1'),
          reason: 'the first page of reviews');
      // The reply as the station wrote it: its line break kept, its
      // markup shown as text.
      expect(app.showsText(StationReviewsCopy.replyHeading), isTrue);
      expect(app.showsText(reply), isTrue);
      expect(app.showsText('10 decembrie 2026'), isTrue);

      List<Map<String, String>> pages() => [
            for (final request in app.server.requests)
              if (request.path == '/api/v1/reviews') request.query,
          ];
      expect(pages().single, containsPair('offset', '0'));
      expect(pages().single, containsPair('limit', '20'));
      final list = find.byKey(const ValueKey('station-reviews-list'));
      for (var i = 0; i < 30 && !app.showsText('Recenzia 25'); i++) {
        await app.tester.drag(list, const Offset(0, -500));
        await app.pumpFor(const Duration(milliseconds: 400));
      }
      expect(app.showsText('Recenzia 25'), isTrue,
          reason: 'the last review, on the second page');
      expect(pages().map((query) => query['offset']), ['0', '20'],
          reason: 'the second page, asked for once, when the list nears '
              'its end');
      await app.tapTooltip('Închide');
      await app.pumpFor(const Duration(seconds: 1));

      // No answer: a way to ask again, which then shows them.
      app.server.reviewListFails = true;
      await app.tapText('Recenzii');
      await app.waitFor(() => app.showsText(StationReviewsCopy.failed),
          reason: 'the error when the reviews do not load');
      app.server.reviewListFails = false;
      await app.tapText(StationReviewsCopy.retry);
      await app.waitFor(() => app.showsText('Recenzia 1'),
          reason: 'the reviews after asking again');
      await app.tapTooltip('Închide');
      await app.pumpFor(const Duration(seconds: 1));

      // A station without reviews says so.
      await app.tapTooltip('Postul următor');
      await app.waitFor(() => app.currentStation != Stations.alpha,
          reason: 'next to change the station');
      await app.tapText('Recenzii');
      await app.waitFor(() => app.showsText(StationReviewsCopy.empty),
          reason: 'the empty list of a station without reviews');
      await app.tapTooltip('Închide');
    });
  });

  group('Playlist stations', () {
    test('a YouTube playlist item loads the whole playlist', (app) async {
      await app.tapStation(Stations.youtubePlaylist);
      await app.waitFor(
          () =>
              app.audio.currentStation.valueOrNull?.slug ==
              Stations.youtubePlaylist.slug,
          reason: 'the playlist station to start');
      await app.openFullPlayer();
      final player = find.byType(YoutubePlayer);
      await app.waitFor(() => player.evaluate().isNotEmpty,
          reason: 'the YouTube player in the full player');
      final youtube = app.tester.widget<YoutubePlayer>(player).controller;

      // A player given the list ID as an array stays blank, with no videos.
      var videos = <String>[];
      final end = DateTime.now().add(const Duration(seconds: 45));
      while (videos.isEmpty && DateTime.now().isBefore(end)) {
        await app.pumpFor(const Duration(seconds: 1));
        try {
          videos = await youtube.playlist;
        } on ArgumentError {
          // Not loaded yet: the player answers null.
        }
      }
      expect(videos, isNotEmpty,
          reason: "the player holds the playlist's videos");
    });

    // A stop leaves the playlist only chosen, as a launch restores the
    // last station: play went down the radio path, to the playlist's
    // placeholder stream, and never loaded an item.
    test('play on a stopped playlist starts its items', (app) async {
      final playlist = GetIt.instance<PlaylistController>();
      await app.tapStation(Stations.youtubePlaylist);
      await app.waitFor(() => playlist.currentItem.valueOrNull != null,
          reason: 'the playlist to start');
      await app.audio.stop();
      expect(playlist.currentItem.valueOrNull, isNull,
          reason: 'a stop leaves the playlist');

      // The play of the mini player, the lock screen or the car: the full
      // player, open for the clip, covers the mini player here.
      app.pressPlayOutsideApp();
      await app.waitFor(
          () =>
              playlist.isActive &&
              playlist.isYoutubeContent.value &&
              playlist.currentItem.valueOrNull != null,
          reason: "play to start the playlist's first item");
    });

    // The station asks for a refresh every 5 s (`playlist_refresh_seconds`):
    // an item an editor adds shows up, and the clip that plays goes on.
    test('a new playlist item shows up while the clip plays on',
        (app) async {
      const station = Stations.audioPlaylist;
      const title = 'E2E Audio Playlist new sermon';
      final playlist = GetIt.instance<PlaylistController>();
      int playlistFetches(DateTime since) => server
          .stationApiRequests(since: since)
          .where((path) => path.endsWith('/station-playlist'))
          .length;
      final tappedAt = await app.tapStation(station);
      await app.waitFor(
          () =>
              app.audio.playbackState.value.playing &&
              playlist.position.value > const Duration(seconds: 1),
          reason: 'the first clip to play');
      final playing = playlist.currentItem.value!.id;
      // The fetch at the start, answered (past any API latency), so only a
      // later refresh can bring the new item.
      await app.waitFor(() => playlistFetches(tappedAt) > 0,
          reason: 'the playlist fetched at the start');
      await app.pumpFor(const Duration(seconds: 4));

      server.catalog.addPlaylistItem(station, title);
      await app.waitFor(
          () => playlist.items.value
              .any((item) => item.id == station.addedAudioItemId),
          reason: 'the next refresh to bring the new item',
          timeout: const Duration(seconds: 15));

      expect(playlistFetches(tappedAt), greaterThanOrEqualTo(2),
          reason: 'a refresh fetched the playlist again');
      expect(playlist.currentItem.value?.id, playing,
          reason: 'the clip that played still plays');
      await app.expectAudioAdvances(const Duration(seconds: 5));
      await app.showPlaylistItems();
      expect(
          find.descendant(
              of: find.byType(PlaylistItemsSheet),
              matching: find.text(title)),
          findsOneWidget,
          reason: 'the playlist\'s items list the new one');
    });
  });

  // A TV channel or a playlist's video shows its picture as fast as the
  // Apple TV app does. The fake server's video HLS (harness/
  // live_video_hls.dart) answers on the device's loopback, so a start
  // here is the app's own time: its player, its pipeline, its awaits.
  group('Video', () {
    /// How long a tap may take to show a video's first frame, and to have
    /// its picture and sound moving: about twice what a debug build takes
    /// on a simulator or emulator (0.1–0.75 s to the first frame). Before
    /// 1.6.2 the iPhone simulator showed no picture at all, and Android's
    /// player hung on the second video it opened.
    const firstFrameWithin = Duration(milliseconds: 1500);
    const movingWithin = Duration(milliseconds: 2500);

    /// The longest the app may go without taking a tap meanwhile.
    const uiStallUnder = Duration(seconds: 1);

    void expectFast(VideoStart start) {
      expect(start.firstFrame, lessThan(firstFrameWithin),
          reason: 'the first frame shows at once ($start)');
      expect(start.moving, lessThan(movingWithin),
          reason: 'the picture and sound move at once ($start)');
      expect(start.longestUiStall, lessThan(uiStallUnder),
          reason: 'the app stays responsive while it starts ($start)');
    }

    String channel(FakeStation station) => '/hls/${station.slug}/';

    test('a TV channel shows its picture at once', (app) async {
      expectFast(await app.expectVideoStarts(channel(Stations.tvOne),
          tap: () => app.tapStation(Stations.tvOne)));
    });

    test('the next TV channel shows its picture at once', (app) async {
      await app.expectVideoStarts(channel(Stations.tvOne),
          tap: () => app.tapStation(Stations.tvOne));
      await app.closeFullPlayer();

      final start = await app.expectVideoStarts(channel(Stations.tvTwo),
          tap: () => app.tapStation(Stations.tvTwo));
      expectFast(start);
      await app.pumpFor(const Duration(seconds: 2));
      final settledAt = DateTime.now();
      await app.pumpFor(const Duration(seconds: 4));
      expect(server.mediaBytesSent(Stations.tvOne, since: settledAt), 0,
          reason: 'the channel before stopped streaming');
    });

    test("a playlist's video starts at once, and so does the next one",
        (app) async {
      const station = Stations.videoPlaylist;
      expectFast(await app.expectVideoStarts('item=1',
          tap: () => app.tapStation(station)));

      await app.showPlaylistItems();
      expectFast(await app.expectVideoStarts('item=2',
          tap: () => app.tapKey('pl-row-${station.secondVideoItemId}')));
    });

    // Only with --dart-define=E2E_EXTRA_VIDEO_URLS=<urls>: how fast real
    // streams on the internet start, one after the other.
    test('videos on the internet start', (app) async {
      const station = Stations.videoPlaylist;
      await app.expectVideoStarts('item=1', tap: () => app.tapStation(station));
      for (final (n, url) in StationCatalog.extraVideoUrls.indexed) {
        await app.showPlaylistItems();
        await app.expectVideoStarts(url,
            tap: () => app.tapKey('pl-row-${station.id * 100 + n}'),
            within: const Duration(seconds: 40));
      }
    }, skip: StationCatalog.extraVideoUrls.isEmpty);
  });

  // Last, for its BACK test: it leaves the app in the background, where
  // the tests above could not drive it. Android doesn't let an app bring
  // itself back.
  group('Leaving the app', () {
    // Android's media notification is not the app's to tap: these tests
    // report its swipe to the app as Android does. That only a paused
    // player can be swiped, and that it leaves with the app's process, is
    // checked by hand on a phone.
    test('the paused player swiped out of the notification bar stops, and '
        'play starts the station again', skip: !Platform.isAndroid,
        (app) async {
      await app.expectPlaying(Stations.alpha,
          since: await app.tapStation(Stations.alpha));
      await app.tapMiniPlayerButton();
      await app.expectSilent();

      await app.swipeAwayNotification();
      await app.waitFor(() => app.audio.player.processingState.name == 'idle',
          reason: 'the player to let go of the stream');
      await app.expectSilent();
      expect(app.currentStation, Stations.alpha,
          reason: 'the mini player keeps the station');

      final playedAt = DateTime.now();
      await app.tapMiniPlayerButton();
      await app.expectPlaying(Stations.alpha, since: playedAt);
    });

    test('after the swipe in the background, play on a headset starts the '
        'station again', skip: !Platform.isAndroid, (app) async {
      await app.expectPlaying(Stations.alpha,
          since: await app.tapStation(Stations.alpha));

      await app.inBackground(() async {
        await app.pressPauseOutsideApp();
        await app.swipeAwayNotification();
        await app.expectSilent();

        final playedAt = app.pressPlayOutsideApp();
        await app.expectPlaying(Stations.alpha, since: playedAt);
      });
    });

    test('a swipe during a call leaves the station to come back after it',
        skip: !Platform.isAndroid, (app) async {
      await app.expectPlaying(Stations.alpha,
          since: await app.tapStation(Stations.alpha));
      app.startCall();
      await app.expectSilent();

      // A stop here would forget that the call's end resumes the station.
      await app.swipeAwayNotification();
      final endedAt = DateTime.now();
      app.endCall();
      await app.expectPlaying(Stations.alpha, since: endedAt);
    });

    test('a swipe reported while the station plays does not stop it',
        skip: !Platform.isAndroid, (app) async {
      await app.expectPlaying(Stations.alpha,
          since: await app.tapStation(Stations.alpha));

      // Android can report a swipe late: the play came in between.
      final swipedAt = DateTime.now();
      await app.swipeAwayNotification();
      await app.expectPlaying(Stations.alpha, since: swipedAt);
    });

    test('after the swipe in the background, the app no longer asks the API '
        'for stations', skip: !Platform.isAndroid, (app) async {
      await app.expectPlaying(Stations.alpha,
          since: await app.tapStation(Stations.alpha));

      await app.inBackground(() async {
        // While it plays in the background the app keeps the songs fresh;
        // a pause ends that a minute later, and the swipe comes before.
        await app.pressPauseOutsideApp();
        await app.swipeAwayNotification();
        // A request already on its way may still land.
        await app.pumpFor(const Duration(seconds: 5));

        // The station sync runs every minute.
        final settledAt = DateTime.now();
        await app.pumpFor(const Duration(seconds: 65));
        expect(server.stationApiRequests(since: settledAt), isEmpty,
            reason: 'nobody sees the stations: no screen, no notification');
      });
    });

    test('BACK on Home leaves the station playing in the background',
        skip: !Platform.isAndroid, (app) async {
      await app.expectPlaying(Stations.alpha,
          since: await app.tapStation(Stations.alpha));

      final leftAt = await app.pressBack();
      await app.expectAudioAdvances(const Duration(seconds: 8));
      expect(
          server.mediaBytesSent(Stations.alpha, since: leftAt), greaterThan(0),
          reason: 'the stream kept coming in the background');
      expect(app.lifecycle, AppLifecycleState.paused,
          reason: 'the app waits in the background, not closed');
    });
  });

  // Each station's `platforms`; the car shows the phone's stations.
  group('Platforms', () {
    test('the list shows only the stations allowed on this phone',
        (app) async {
      expect(await app.listsStation(Stations.alpha), isTrue,
          reason: 'a station without platforms shows everywhere');
      expect(await app.listsStation(Stations.phoneOnly), isTrue,
          reason: app.describe());
      expect(await app.listsStation(Stations.elsewhere), isFalse,
          reason: 'only the website and Apple TV may show it');
    });

    test('a link to a station not allowed on this phone plays nothing',
        (app) async {
      await app.openLink(
          'https://www.radiocrestin.ro/${Stations.elsewhere.slug}');
      await app.expectSilent(duration: const Duration(seconds: 5));

      final openedAt = DateTime.now();
      await app.openLink(
          'https://www.radiocrestin.ro/${Stations.phoneOnly.slug}');
      await app.expectPlaying(Stations.phoneOnly, since: openedAt);
    });

    test("the car's media browser lists the phone's stations", (app) async {
      final carList =
          await app.audio.getChildren(AndroidAutoBrowseIds.allStations);
      expect([for (final item in carList) item.extras?['station_slug']],
          unorderedEquals([for (final station in Stations.all) station.slug]));
      expect(await app.audio.search(Stations.elsewhere.title), isEmpty,
          reason: 'the car finds no station the phone does not show');
    });
  });
}

/// The device counts of a shared case (absent: 0, not closed).
AnnouncementCounts _countsFromCase(Map counts) => AnnouncementCounts(
      impressions: counts['impressions'] as int? ?? 0,
      clicks: counts['clicks'] as int? ?? 0,
      impressionsAfterClicks: counts['impressions_after_clicks'] as int? ?? 0,
      dismissed: counts['dismissed'] as bool? ?? false,
      started: counts['started'] as bool? ?? false,
      returns: counts['returns'] as int? ?? 0,
      waited: counts['waited'] as int? ?? 0,
    );

/// Forgets every announcement the device kept or was told, as a fresh
/// install, and starts the announcements anew.
Future<void> _forgetAnnouncements(RadioApp app) async {
  final prefs = await SharedPreferences.getInstance();
  for (final key in prefs.getKeys().toList()) {
    if (key.startsWith('announcements_')) await prefs.remove(key);
  }
  await app.coldStartAnnouncements();
}

/// Taps the first [text] inside the rich text under [within], as a finger
/// on those words does.
Future<void> tapText(RadioApp app, Finder within, String text) async {
  final richText = find.descendant(of: within, matching: find.byType(RichText));
  final paragraph = app.tester.renderObject<RenderParagraph>(richText.first);
  final start = paragraph.text.toPlainText().indexOf(text);
  expect(start, greaterThanOrEqualTo(0), reason: '"$text" in the text');
  final box = paragraph
      .getBoxesForSelection(
          TextSelection(baseOffset: start, extentOffset: start + text.length))
      .first;
  await app.tester.tapAt(paragraph.localToGlobal(box.toRect().center));
  await app.tester.pump();
}

/// Forgets what the device kept about stories (and when the last home
/// card closed), then starts their service again: a device that never saw
/// one.
Future<void> _forgetStories(RadioApp app) async {
  final prefs = await SharedPreferences.getInstance();
  for (final key in prefs.getKeys().toList()) {
    if (key.startsWith('stories_')) await prefs.remove(key);
  }
  await prefs.remove('promo_card_closed_at_actions');
  await app.coldStartStories();
}

/// Counts [count] more of the actions the home cards wait for.
Future<void> _countReviewActions(int count) async {
  final prefs = await SharedPreferences.getInstance();
  final status = jsonDecode(prefs.getString('_reviewStatus') ?? '{}') as Map;
  status['actions_made'] = (status['actions_made'] as int? ?? 0) + count;
  await prefs.setString('_reviewStatus', jsonEncode(status));
}
