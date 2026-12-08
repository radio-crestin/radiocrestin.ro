import 'package:radio_crestin/appAudioHandler.dart';

import 'station_catalog.dart';

/// A run of next presses: each station pressed to and when, to tell
/// which of them the app should never load.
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
  /// loads nothing for them (`AppAudioHandler.quickPressSettle`). Less a
  /// margin: the test notes a press a little before the app handles it.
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
}
