import 'fake_radio_server.dart';

/// What happened between a press and the station's first audio, for a
/// timing report: each step's time after the press, and the requests its
/// stream made.
class StartTiming {
  StartTiming(this.label, {required this.pressedAt});

  /// What was pressed, e.g. "tap HLS".
  final String label;
  final DateTime pressedAt;

  /// The player had the station: its title on the screen.
  Duration? shown;

  /// The player started loading its stream (the load's attempt).
  Duration? loadStarted;

  /// The stream's load completed.
  Duration? loaded;

  /// Playing and ready: its audio comes out.
  Duration? playing;

  /// The station's stream requests since the press.
  List<ServedRequest> requests = const [];

  /// The app's other requests until it played (API, images): what shares
  /// the network with the stream's.
  List<ServedRequest> otherRequests = const [];

  Duration since(DateTime at) => at.difference(pressedAt);

  /// One line: the steps, in milliseconds after the press.
  String get summary => '[START] $label: shown ${_ms(shown)}, load '
      '${_ms(loadStarted)}, first request ${_ms(_firstRequest)}, loaded '
      '${_ms(loaded)}, playing ${_ms(playing)} '
      '(${requests.length} requests before it)';

  Duration? get _firstRequest =>
      requests.isEmpty ? null : since(requests.first.at);

  /// Each request: when it arrived, its first byte and its end, its size;
  /// the stream's, then the others (marked with their origin).
  List<String> get trace => [
        for (final r in requests) _line(r, ''),
        for (final r in otherRequests) _line(r, '${r.origin.name} '),
      ];

  String _line(ServedRequest r, String tag) =>
      '    $tag+${_ms(since(r.at))} ${r.path.split('/').last} '
      'first byte +${_ms(_at(r.firstByteAt))} '
      'done +${_ms(_at(r.doneAt))} ${r.bytesSent} B';

  Duration? _at(DateTime? at) => at == null ? null : since(at);

  static String _ms(Duration? d) => d == null ? '-' : '${d.inMilliseconds}';
}

/// The median of [values], for a report over several rounds.
Duration median(List<Duration> values) {
  final sorted = [...values]..sort();
  final middle = sorted.length ~/ 2;
  if (sorted.length.isOdd) return sorted[middle];
  return (sorted[middle - 1] + sorted[middle]) ~/ 2;
}

/// The report of [timings], one line per label with its median, min and
/// max time to play.
List<String> startReport(List<StartTiming> timings) {
  final byLabel = <String, List<Duration>>{};
  for (final t in timings) {
    final playing = t.playing;
    if (playing != null) byLabel.putIfAbsent(t.label, () => []).add(playing);
  }
  return [
    for (final MapEntry(key: label, value: values) in byLabel.entries)
      _reportLine(label, [...values]..sort()),
  ];
}

String _reportLine(String label, List<Duration> sorted) =>
    '[START] $label: median ${median(sorted).inMilliseconds} ms, '
    'min ${sorted.first.inMilliseconds}, '
    'max ${sorted.last.inMilliseconds} (n=${sorted.length})';
