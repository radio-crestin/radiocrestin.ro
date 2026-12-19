import 'dart:convert';

/// One variant of an HLS master playlist: a rendition of the video at a
/// size and bit rate (`#EXT-X-STREAM-INF`).
class HlsVariant {
  const HlsVariant({
    required this.uri,
    required this.bandwidth,
    required this.codecs,
    this.width,
    this.height,
    this.audioGroup,
    required this.attributes,
  });

  /// Its media playlist, absolute.
  final Uri uri;

  /// Peak bits per second.
  final int bandwidth;
  final String codecs;
  final int? width;
  final int? height;

  /// The `#EXT-X-MEDIA` audio group it plays its sound from, if separate.
  final String? audioGroup;

  /// Its `#EXT-X-STREAM-INF` attribute list, as the master wrote it.
  final String attributes;

  /// Plays everywhere: H.264 video and AAC sound (or no codecs given), not
  /// HEVC, Dolby Vision or AC-3, which not every phone decodes.
  bool get isWidelyPlayable {
    final list = codecs.toLowerCase();
    if (list.isEmpty) return true;
    return list.split(',').map((codec) => codec.trim()).every((codec) =>
        codec.startsWith('avc') || codec.startsWith('mp4a'));
  }
}

/// An HLS master playlist, read to hand libmpv one variant alone.
///
/// libmpv (through FFmpeg's HLS demuxer) opens every variant's playlist,
/// every audio rendition and the first segment of each before it plays,
/// one request after the other, and then plays the highest variant without
/// ever adapting. Apple's sample stream (24 variants) took 35 s to its
/// first frame that way. Given a master of one variant, it fetches that
/// variant and its sound only.
class HlsMasterPlaylist {
  HlsMasterPlaylist._(this.header, this.variants, this._audio);

  /// Reads [text], fetched from [uri] (after any redirect), or null when it
  /// is not a master playlist (a media playlist, or not HLS at all).
  static HlsMasterPlaylist? parse(Uri uri, String text) {
    if (!text.trimLeft().startsWith('#EXTM3U')) return null;
    final header = <String>[];
    final variants = <HlsVariant>[];
    final audio = <String, List<String>>{};
    String? streamInf;
    for (final raw in const LineSplitter().convert(text)) {
      final line = raw.trim();
      if (line.isEmpty) continue;
      if (streamInf != null && !line.startsWith('#')) {
        variants.add(_variant(uri.resolve(line), streamInf));
        streamInf = null;
      } else if (line.startsWith('#EXT-X-STREAM-INF:')) {
        streamInf = line.substring('#EXT-X-STREAM-INF:'.length);
      } else if (line.startsWith('#EXT-X-MEDIA:')) {
        final attributes = _attributes(line.substring('#EXT-X-MEDIA:'.length));
        if (attributes['TYPE'] == 'AUDIO') {
          audio
              .putIfAbsent(_unquote(attributes['GROUP-ID']) ?? '', () => [])
              .add(_absoluteUri(line, uri));
        }
      } else if (_keepsInHeader(line)) {
        header.add(line);
      }
    }
    if (variants.isEmpty) return null;
    return HlsMasterPlaylist._(header, variants, audio);
  }

  /// The playlist-wide tags: version, independent segments, start, ...
  final List<String> header;

  /// The variants, in the master's order.
  final List<HlsVariant> variants;

  /// Each audio group's `#EXT-X-MEDIA` lines, URIs made absolute.
  final Map<String, List<String>> _audio;

  /// The variant to start with when the listener picked no quality: the
  /// sharpest that is at most [maxHeight] tall (the screen's need; libmpv
  /// will not adapt), else the smallest. H.264 and AAC ones first.
  HlsVariant pick({required int maxHeight}) {
    final playable = variants.where((v) => v.isWidelyPlayable).toList();
    final pool = playable.isEmpty ? variants : playable;
    final sorted = [...pool]..sort(_bySize);
    final fitting = sorted.where((v) => (v.height ?? 0) <= maxHeight);
    return fitting.isEmpty ? sorted.first : fitting.last;
  }

  /// The playable variant closest to [height] (and [bandwidth] among
  /// equally tall ones), for a quality the listener picked.
  HlsVariant closestTo({required int height, int? bandwidth}) {
    final playable = variants.where((v) => v.isWidelyPlayable).toList();
    final pool = playable.isEmpty ? variants : playable;
    int distance(HlsVariant v) =>
        ((v.height ?? 0) - height).abs() * 100000000 +
        (bandwidth == null ? 0 : (v.bandwidth - bandwidth).abs());
    return pool.reduce((a, b) => distance(b) < distance(a) ? b : a);
  }

  /// A master playlist of [variant] alone, with only its audio group's
  /// default rendition, every URI absolute: what libmpv opens.
  ///
  /// Subtitles and closed captions go: libmpv does not show them here.
  String narrowedTo(HlsVariant variant) {
    final group = variant.audioGroup;
    final renditions = group == null ? const <String>[] : _audio[group] ?? [];
    final rendition = renditions.isEmpty
        ? null
        : renditions.firstWhere((line) => line.contains('DEFAULT=YES'),
            orElse: () => renditions.first);
    final attributes = variant.attributes
        .replaceAll(RegExp(r',?SUBTITLES="[^"]*"'), '')
        .replaceAll(RegExp(r',?CLOSED-CAPTIONS=("[^"]*"|NONE)'), '')
        .replaceFirst(RegExp('^,'), '');
    return [
      '#EXTM3U',
      ...header,
      if (rendition != null) rendition,
      '#EXT-X-STREAM-INF:$attributes',
      variant.uri.toString(),
      '',
    ].join('\n');
  }

  static int _bySize(HlsVariant a, HlsVariant b) {
    final byHeight = (a.height ?? 0).compareTo(b.height ?? 0);
    return byHeight != 0 ? byHeight : a.bandwidth.compareTo(b.bandwidth);
  }

  static HlsVariant _variant(Uri uri, String attributeList) {
    final attributes = _attributes(attributeList);
    final resolution = attributes['RESOLUTION']?.split('x');
    return HlsVariant(
      uri: uri,
      bandwidth: int.tryParse(attributes['BANDWIDTH'] ?? '') ?? 0,
      codecs: _unquote(attributes['CODECS']) ?? '',
      width: int.tryParse(resolution?.first ?? ''),
      height: int.tryParse(resolution?.last ?? ''),
      audioGroup: _unquote(attributes['AUDIO']),
      attributes: attributeList,
    );
  }

  /// Tags that describe the whole playlist, kept in the narrowed one.
  static bool _keepsInHeader(String line) =>
      line.startsWith('#EXT-X-VERSION') ||
      line.startsWith('#EXT-X-INDEPENDENT-SEGMENTS') ||
      line.startsWith('#EXT-X-START');

  /// An `#EXT-X-MEDIA` line with its `URI` resolved against [base].
  static String _absoluteUri(String line, Uri base) =>
      line.replaceFirstMapped(RegExp(r'URI="([^"]*)"'),
          (match) => 'URI="${base.resolve(match.group(1)!)}"');

  static final _attribute = RegExp(r'([A-Z0-9-]+)=("[^"]*"|[^,]*)');

  static Map<String, String> _attributes(String list) => {
        for (final match in _attribute.allMatches(list))
          match.group(1)!: match.group(2)!,
      };

  static String? _unquote(String? value) => value?.replaceAll('"', '');
}
