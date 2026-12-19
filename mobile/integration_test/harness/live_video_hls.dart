import 'dart:convert';
import 'dart:typed_data';

import 'video_media.g.dart';

/// A video HLS stream as a TV channel's CDN serves it: a master playlist
/// of two variants (low and high), each a live window of short MPEG-TS
/// segments; or, for a playlist's video item, a finite (VOD) one.
///
/// Every segment is the same 1.92 s of picture and tone
/// ([videoSegmentBase64]), its timestamps and continuity counters moved
/// to its place in the stream, so a player sees one continuous video.
/// Both variants serve the same segments under their own names: a test
/// tells from the requests which variant the player started with.
class LiveVideoHls {
  LiveVideoHls({DateTime? now}) : _start = (now ?? DateTime.now()).toUtc();

  static const segmentDuration = Duration(milliseconds: 1920);

  /// 90 kHz ticks per segment: what each next segment's clock moves on.
  static const _ticksPerSegment = 1920 * 90;

  /// A live window of 38 s, as short as TV CDNs keep.
  static const windowSegments = 20;

  /// The variants, lowest first, by name: their declared peak bit rate
  /// and picture size.
  static const variants = {
    'low': (bandwidth: 300000, resolution: '320x180'),
    'high': (bandwidth: 2500000, resolution: '1280x720'),
  };

  static const masterFile = 'video.m3u8';
  static const vodMasterFile = 'video-vod.m3u8';

  static final Uint8List _segment = base64Decode(videoSegmentBase64);
  static final Map<int, int> _packetsPerPid = _countPayloadPackets(_segment);

  final DateTime _start;

  /// The sequence number of the newest complete segment at [now].
  int liveSequence([DateTime? now]) {
    final elapsed = (now ?? DateTime.now()).toUtc().difference(_start);
    return windowSegments +
        elapsed.inMicroseconds ~/ segmentDuration.inMicroseconds;
  }

  /// The master playlist: the high variant listed first, as most CDNs
  /// do, so a player that takes the first one starts high.
  static String master({required bool vod}) {
    final prefix = vod ? 'video-vod' : 'video';
    final lines = [
      '#EXTM3U',
      '#EXT-X-VERSION:3',
      for (final MapEntry(key: name, value: v) in variants.entries.toList()
          .reversed) ...[
        '#EXT-X-STREAM-INF:BANDWIDTH=${v.bandwidth},'
            'RESOLUTION=${v.resolution},CODECS="avc1.42c00c,mp4a.40.2"',
        '$prefix-$name.m3u8',
      ],
    ];
    return '${lines.join('\n')}\n';
  }

  /// The [variant]'s live media playlist at [now].
  String livePlaylist(String variant, {DateTime? now}) {
    final last = liveSequence(now);
    return _mediaPlaylist('$variant-', first: last - windowSegments + 1,
        last: last);
  }

  /// How many segments a video item has: 57.6 s.
  static const vodSegments = 30;

  /// The [variant]'s playlist of a video item, from its start to its end.
  static String vodPlaylist(String variant) => _mediaPlaylist(
      '$vodSegmentPrefix$variant-',
      first: 0,
      last: vodSegments - 1,
      vod: true);

  /// What a video item's segment names start with, before the variant.
  static const vodSegmentPrefix = 'vod-';

  static String _mediaPlaylist(
    String segmentPrefix, {
    required int first,
    required int last,
    bool vod = false,
  }) {
    final seconds = segmentDuration.inMicroseconds / 1e6;
    final lines = [
      '#EXTM3U',
      '#EXT-X-VERSION:3',
      '#EXT-X-TARGETDURATION:2',
      '#EXT-X-MEDIA-SEQUENCE:$first',
      if (vod) '#EXT-X-PLAYLIST-TYPE:VOD',
      for (var sequence = first; sequence <= last; sequence++) ...[
        '#EXTINF:${seconds.toStringAsFixed(3)},',
        '$segmentPrefix$sequence.ts',
      ],
      if (vod) '#EXT-X-ENDLIST',
    ];
    return '${lines.join('\n')}\n';
  }

  /// The sequence number in a segment's file name (`low-42.ts`,
  /// `vod-low-3.ts`), or null.
  static int? sequenceOf(String file) {
    final match = RegExp(r'^(?:vod-)?[a-z]+-(\d+)\.ts$').firstMatch(file);
    return match == null ? null : int.parse(match.group(1)!);
  }

  /// Segment [sequence]: the segment's bytes, its clock moved on by
  /// [sequence] segments.
  static Uint8List segment(int sequence) {
    final bytes = Uint8List.fromList(_segment);
    final ticks = sequence * _ticksPerSegment;
    for (var at = 0; at + 188 <= bytes.length; at += 188) {
      _shiftPacket(bytes, at, ticks, sequence);
    }
    return bytes;
  }

  /// Moves one 188-byte TS packet's PCR, PTS and DTS on by [ticks], and its
  /// continuity counter on by the packets of its PID in [sequence]
  /// segments before it.
  static void _shiftPacket(Uint8List b, int at, int ticks, int sequence) {
    final pid = ((b[at + 1] & 0x1F) << 8) | b[at + 2];
    final control = (b[at + 3] >> 4) & 0x3;
    if (control & 0x1 != 0) {
      final count = _packetsPerPid[pid] ?? 0;
      final counter = (b[at + 3] + sequence * count) & 0xF;
      b[at + 3] = (b[at + 3] & 0xF0) | counter;
    }
    var payload = at + 4;
    if (control & 0x2 != 0) {
      final length = b[at + 4];
      if (length > 0 && b[at + 5] & 0x10 != 0) _shiftPcr(b, at + 6, ticks);
      payload += 1 + length;
    }
    final startsPes = b[at + 1] & 0x40 != 0 &&
        control & 0x1 != 0 &&
        payload + 14 <= at + 188 &&
        b[payload] == 0 &&
        b[payload + 1] == 0 &&
        b[payload + 2] == 1;
    if (!startsPes) return;
    final flags = b[payload + 7] >> 6;
    if (flags & 0x2 != 0) _shiftTimestamp(b, payload + 9, ticks);
    if (flags == 0x3) _shiftTimestamp(b, payload + 14, ticks);
  }

  /// A PES timestamp: 33 bits over 5 bytes, with marker bits.
  static void _shiftTimestamp(Uint8List b, int at, int ticks) {
    final value = ((b[at] >> 1) & 0x7) << 30 |
        b[at + 1] << 22 |
        (b[at + 2] >> 1) << 15 |
        b[at + 3] << 7 |
        b[at + 4] >> 1;
    final moved = (value + ticks) & 0x1FFFFFFFF;
    b[at] = (b[at] & 0xF1) | ((moved >> 29) & 0xE);
    b[at + 1] = (moved >> 22) & 0xFF;
    b[at + 2] = ((moved >> 14) & 0xFE) | 0x1;
    b[at + 3] = (moved >> 7) & 0xFF;
    b[at + 4] = ((moved << 1) & 0xFE) | 0x1;
  }

  /// A PCR's 33-bit base (the 9-bit extension stays).
  static void _shiftPcr(Uint8List b, int at, int ticks) {
    final base = b[at] << 25 |
        b[at + 1] << 17 |
        b[at + 2] << 9 |
        b[at + 3] << 1 |
        b[at + 4] >> 7;
    final moved = (base + ticks) & 0x1FFFFFFFF;
    b[at] = (moved >> 25) & 0xFF;
    b[at + 1] = (moved >> 17) & 0xFF;
    b[at + 2] = (moved >> 9) & 0xFF;
    b[at + 3] = (moved >> 1) & 0xFF;
    b[at + 4] = (b[at + 4] & 0x7F) | ((moved & 0x1) << 7);
  }

  /// How many packets with a payload each PID has in [segment]: its
  /// continuity counter steps that far per segment.
  static Map<int, int> _countPayloadPackets(Uint8List segment) {
    final counts = <int, int>{};
    for (var at = 0; at + 188 <= segment.length; at += 188) {
      if ((segment[at + 3] >> 4) & 0x1 == 0) continue;
      final pid = ((segment[at + 1] & 0x1F) << 8) | segment[at + 2];
      counts[pid] = (counts[pid] ?? 0) + 1;
    }
    return counts;
  }
}
