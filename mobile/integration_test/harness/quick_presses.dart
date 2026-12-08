import 'package:flutter_test/flutter_test.dart';
import 'package:radio_crestin/appAudioHandler.dart';

import 'fake_radio_server.dart';
import 'station_catalog.dart';

/// A run of next presses: each station pressed to and when, to tell
/// which of them the app passed over, and check it cancelled their loads.
class QuickPresses {
  final List<FakeStation> stations = [];
  final List<DateTime> times = [];

  void add(FakeStation station, DateTime at) {
    stations.add(station);
    times.add(at);
  }

  FakeStation get last => stations.last;
  DateTime get lastAt => times.last;

  /// The stations passed over quickly: pressed within the settle time of
  /// the press before, and left within it by the next press, so the app
  /// asks for nothing beside their stream (`AppAudioHandler.quickPressSettle`).
  /// Less a margin: the test notes a press a little before the app handles
  /// it.
  List<FakeStation> get passedOver => [
        for (var i = 1; i < stations.length - 1; i++)
          if (_quick(i) && _quick(i + 1)) stations[i],
      ];

  bool _quick(int i) =>
      times[i].difference(times[i - 1]) <
      AppAudioHandler.quickPressSettle - const Duration(milliseconds: 50);

  /// The gaps between the presses, for a failure's message.
  String get gaps => [
        for (var i = 1; i < times.length; i++)
          '${times[i].difference(times[i - 1]).inMilliseconds} ms',
      ].join(', ');

  /// Expects each station passed over to have asked for no more than the
  /// start of its stream: its HLS playlists (the player's, and the app's
  /// own for the song timeline), or one MP3 connection. The next press
  /// cancelled its load before an answer came (with a round trip longer
  /// than the presses' gaps), so no segment followed. With [songHistory],
  /// it asked for no song history either.
  void expectPassedOverCancelled(
    FakeRadioServer server, {
    required bool songHistory,
  }) {
    expect(passedOver, isNotEmpty,
        reason: 'the presses came $gaps apart: this device is too busy to '
            'press quickly');
    for (final station in passedOver) {
      final asked = server.requests
          .where((r) => !r.at.isBefore(times.first))
          .where((r) =>
              (r.isMedia && r.station == station.slug) ||
              (songHistory &&
                  r.path == '/api/v1/stations-metadata-history' &&
                  r.query['station_slug'] == station.slug))
          .map((r) => r.path)
          .toList();
      final mp3 = asked.where((path) => path.endsWith('.mp3'));
      final startOnly = mp3.length <= 1 &&
          asked.every((path) => path.endsWith('.m3u8') || mp3.contains(path));
      expect(startOnly, isTrue,
          reason: '${station.title} was passed over: its load is cancelled '
              'after the start of its stream, but it asked for $asked '
              '(presses $gaps apart)');
    }
  }
}
