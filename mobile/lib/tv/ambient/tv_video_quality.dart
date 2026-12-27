import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';

/// One encoding of a background video (`qualities` in
/// `/api/v1/background-videos/`): a fragmented MP4 that loops on its own,
/// also an HLS variant of the video's `hls_url` (by byte ranges).
@immutable
class TvVideoQuality {
  const TvVideoQuality({
    required this.name,
    required this.url,
    this.width = 0,
    this.height = 0,
    this.codecs = '',
    this.bitrate = 0,
    this.bytes = 0,
  });

  /// Null without a name or an address.
  static TvVideoQuality? fromJson(Object? json) {
    if (json is! Map<String, dynamic>) return null;
    final name = json['name'];
    final url = json['url'];
    if (name is! String || url is! String || name.isEmpty || url.isEmpty) {
      return null;
    }
    int number(String key) => switch (json[key]) {
          final num n => n.toInt(),
          _ => 0,
        };
    return TvVideoQuality(
      name: name,
      url: url,
      width: number('width'),
      height: number('height'),
      codecs: switch (json['codecs']) {
        final String codecs => codecs,
        _ => '',
      },
      bitrate: number('bitrate'),
      bytes: number('bytes'),
    );
  }

  /// "2160p-hevc", "1080p-hevc", "1080p-avc", "720p-avc".
  final String name;
  final String url;
  final int width;
  final int height;

  /// The RFC 6381 codecs: "hvc1.2.4.L150.B0", "avc1.640028".
  final String codecs;
  final int bitrate;
  final int bytes;

  bool get isHevc => codecs.startsWith('hvc1') || codecs.startsWith('hev1');
  bool get isAvc => codecs.startsWith('avc1') || codecs.startsWith('avc3');
}

/// What this TV can show and decode, as `MainActivity` reads it from
/// Android (`videoCapabilities`): the display's largest mode, not the
/// 1080p the app is drawn at, and the largest picture a hardware HEVC
/// Main 10 decoder plays at 24 fps (0 x 0 without one).
@immutable
class TvVideoCapabilities {
  const TvVideoCapabilities({
    required this.displayWidth,
    required this.displayHeight,
    required this.hevcMain10Width,
    required this.hevcMain10Height,
  });

  static TvVideoCapabilities? fromMap(Object? map) {
    if (map is! Map) return null;
    int? number(String key) => switch (map[key]) {
          final num n => n.toInt(),
          _ => null,
        };
    final displayWidth = number('displayWidth');
    final displayHeight = number('displayHeight');
    if (displayWidth == null || displayHeight == null) return null;
    return TvVideoCapabilities(
      displayWidth: displayWidth,
      displayHeight: displayHeight,
      hevcMain10Width: number('hevcMain10Width') ?? 0,
      hevcMain10Height: number('hevcMain10Height') ?? 0,
    );
  }

  final int displayWidth;
  final int displayHeight;
  final int hevcMain10Width;
  final int hevcMain10Height;

  /// The screen is 4K (3840 x 2160) or more.
  bool get shows4k => _fits(displayWidth, displayHeight, 3840, 2160);

  /// A hardware decoder plays HEVC Main 10 at [width] x [height].
  bool decodesHevcMain10(int width, int height) =>
      _fits(hevcMain10Width, hevcMain10Height, width, height);

  static bool _fits(int width, int height, int needWidth, int needHeight) =>
      width >= needWidth && height >= needHeight;

  static const _channel = MethodChannel('com.radiocrestin.app');
  static Future<TvVideoCapabilities?>? _asked;

  /// This TV's, asked once a session; null when Android could not say.
  static Future<TvVideoCapabilities?> current() => _asked ??= _ask();

  static Future<TvVideoCapabilities?> _ask() async {
    try {
      final answer = fromMap(await _channel.invokeMethod('videoCapabilities'));
      debugPrint('TvVideoCapabilities: $answer');
      return answer;
    } catch (e) {
      debugPrint('TvVideoCapabilities: unknown: $e');
      return null;
    }
  }

  @override
  String toString() => 'display ${displayWidth}x$displayHeight, '
      'HEVC Main 10 ${hevcMain10Width}x$hevcMain10Height';
}

/// Which of a video's [TvVideoQuality]s this TV keeps on disk, as Apple
/// TV's `BackgroundVideo.keptQuality`.
abstract final class TvVideoQualityChoice {
  /// The qualities this app keeps, best first, by name, with what to
  /// match when a list names them otherwise.
  static const _ladder = [
    (name: '2160p-hevc', height: 2160, hevc: true),
    (name: '1080p-hevc', height: 1080, hevc: true),
    (name: '1080p-avc', height: 1080, hevc: false),
  ];

  /// Whether a 4K TV keeps the 4K fire. Off until a real 4K Android TV
  /// plays it smoothly: media_kit copies each decoded frame back to draw it
  /// (about 600 MB/s at 4K 10-bit, two decoders at the switch), which may
  /// stutter on a weak TV box. 1080p HEVC looks as sharp there (VMAF 96).
  static const keeps4k = false;

  /// The quality [tv] keeps: 4K HEVC only with [keeps4k], on a 4K screen
  /// whose hardware decodes HEVC Main 10 at 4K; 1080p HEVC when it does at
  /// 1080p; else 1080p H.264, which every TV plays, also when [tv] is
  /// unknown.
  static String nameFor(TvVideoCapabilities? tv) {
    if (tv == null) return '1080p-avc';
    if (keeps4k && tv.shows4k && tv.decodesHevcMain10(3840, 2160)) {
      return '2160p-hevc';
    }
    if (tv.decodesHevcMain10(1920, 1080)) return '1080p-hevc';
    return '1080p-avc';
  }

  /// The quality of [qualities] [tv] keeps: the one [nameFor] names, else
  /// the next one down the ladder; a quality named otherwise counts by its
  /// height and codec. Else the first H.264 one; null when there is none
  /// (the video's `video_url` then).
  static TvVideoQuality? keptOf(
    List<TvVideoQuality> qualities,
    TvVideoCapabilities? tv,
  ) {
    final wanted = nameFor(tv);
    final rungs = _ladder.skipWhile((rung) => rung.name != wanted);
    for (final rung in rungs) {
      final match = qualities.where((q) => q.name == rung.name).firstOrNull ??
          qualities
              .where(
                (q) =>
                    q.height == rung.height && (rung.hevc ? q.isHevc : q.isAvc),
              )
              .firstOrNull;
      if (match != null) return match;
    }
    return qualities.where((q) => q.isAvc).firstOrNull;
  }

  /// The quality to stream while the kept one downloads: the kept one, at
  /// most 1080p (a 4K TV streams 1080p HEVC; its 4K comes from the file).
  static TvVideoQuality? streamedOf(
    List<TvVideoQuality> qualities,
    TvVideoQuality? kept,
  ) {
    if (kept == null || kept.height <= 1080) return kept;
    return qualities
            .where((q) => q.height == 1080 && q.isHevc == kept.isHevc)
            .firstOrNull ??
        qualities.where((q) => q.height == 1080 && q.isAvc).firstOrNull;
  }
}
