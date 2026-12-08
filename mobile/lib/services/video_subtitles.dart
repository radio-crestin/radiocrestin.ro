import 'package:media_kit/media_kit.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// The subtitles a video carries and the listener's choice of them, as
/// Apple TV's `SubtitleSelection`: the choice is kept across videos and
/// launches as a language, or as "off", and given to each new video that
/// has it; until the listener chooses, libmpv's own pick stands.
abstract final class VideoSubtitles {
  /// Where the choice is kept: a language ("en"), or "off".
  static const savedKey = 'tv.subtitleLanguage';
  static const _off = 'off';

  /// The tracks a listener picks among: real ones, not libmpv's "auto"
  /// and "no", nor the closed captions carried in the video (CEA-608/708),
  /// which libmpv decodes to no text here: chosen, they showed nothing (as
  /// on Apple TV).
  static List<SubtitleTrack> choosable(List<SubtitleTrack> tracks) => [
        for (final t in tracks)
          if (t.id != 'auto' &&
              t.id != 'no' &&
              !(t.codec ?? '').startsWith('eia_'))
            t,
      ];

  /// The WebVTT subtitles an HLS master playlist names (its `SUBTITLES`
  /// renditions), as tracks libmpv loads from their own playlist: its HLS
  /// reader leaves them out of the video's tracks.
  static List<SubtitleTrack> renditions(String master, Uri base) => [
        for (final line in master.split('\n'))
          if (line.startsWith('#EXT-X-MEDIA:') &&
              _attribute(line, 'TYPE') == 'SUBTITLES' &&
              _attribute(line, 'FORCED') != 'YES')
            if (_attribute(line, 'URI') case final uri?)
              SubtitleTrack.uri(
                base.resolve(uri).toString(),
                title: _attribute(line, 'NAME'),
                language: _attribute(line, 'LANGUAGE'),
              ),
      ];

  static String? _attribute(String line, String name) {
    final match = RegExp('[:,]$name=(?:"([^"]*)"|([^,]*))').firstMatch(line);
    return match == null ? null : match.group(1) ?? match.group(2);
  }

  /// Whether [track] shows subtitles.
  static bool isShown(SubtitleTrack track) =>
      track.id != 'no' && track.id != 'auto';

  /// The track to give a new video, from the saved choice; null keeps
  /// libmpv's pick.
  static SubtitleTrack? savedChoice(
      SharedPreferences? prefs, List<SubtitleTrack> tracks) {
    final saved = prefs?.getString(savedKey);
    if (saved == null) return null;
    if (saved == _off) return SubtitleTrack.no();
    for (final t in tracks) {
      if (baseLanguage(t.language) == saved) return t;
    }
    return null;
  }

  /// Keeps [track]'s language, or "off". A track without a language can't
  /// be found again in another video: the choice before it stays.
  static Future<void> save(
      SharedPreferences? prefs, SubtitleTrack track) async {
    if (!isShown(track)) {
      await prefs?.setString(savedKey, _off);
      return;
    }
    final language = baseLanguage(track.language);
    if (language != null) await prefs?.setString(savedKey, language);
  }

  /// A finished (VOD) WebVTT playlist's segments as one WebVTT document,
  /// each cue once (a cue spanning two segments is in both): libmpv reads
  /// a subtitle playlist from its start at playback pace, so a video
  /// resumed at 9 minutes showed no line for 9 minutes. Null for a live
  /// playlist, which libmpv streams as it goes.
  static Future<String?> wholeWebVtt(
    Uri playlist,
    Future<String> Function(Uri) fetch,
  ) async {
    final text = await fetch(playlist);
    if (!text.contains('#EXT-X-ENDLIST') &&
        !text.contains('#EXT-X-PLAYLIST-TYPE:VOD')) {
      return null;
    }
    final segments = [
      for (final line in text.split('\n'))
        if (line.trim().isNotEmpty && !line.startsWith('#'))
          playlist.resolve(line.trim()),
    ];
    final cues = <String>{};
    const batch = 8;
    for (var i = 0; i < segments.length; i += batch) {
      final texts = await Future.wait(segments.skip(i).take(batch).map(fetch));
      for (final vtt in texts) {
        cues.addAll(_cues(vtt));
      }
    }
    return ['WEBVTT', ...cues].join('\n\n');
  }

  /// A WebVTT segment's cues, without its header and their numbers.
  static Iterable<String> _cues(String vtt) => vtt
          .replaceAll('\r', '')
          .split(RegExp(r'\n\s*\n'))
          .map((block) => block.trim().split('\n'))
          .map((lines) {
        final timing = lines.indexWhere((l) => l.contains('-->'));
        return timing < 0 ? '' : lines.skip(timing).join('\n');
      }).where((cue) => cue.isNotEmpty);

  /// "en" for "en", "eng" and "en-US".
  static String? baseLanguage(String? tag) {
    if (tag == null || tag.isEmpty) return null;
    final base = tag.split(RegExp('[-_]')).first.toLowerCase();
    return _twoLetter[base] ?? base;
  }

  /// A track's name in Romanian: its language ("Engleză"), else its title.
  static String name(SubtitleTrack track) {
    final language = baseLanguage(track.language);
    final named = _names[language];
    if (named != null) return named;
    final title = track.title;
    if (title != null && title.isNotEmpty) return title;
    return language?.toUpperCase() ?? 'Subtitrare ${track.id}';
  }

  static const _twoLetter = <String, String>{
    'eng': 'en',
    'ron': 'ro',
    'rum': 'ro',
    'fra': 'fr',
    'fre': 'fr',
    'spa': 'es',
    'deu': 'de',
    'ger': 'de',
    'ita': 'it',
    'jpn': 'ja',
    'hun': 'hu',
    'rus': 'ru',
    'ukr': 'uk',
    'por': 'pt',
  };

  static const _names = {
    'ro': 'Română',
    'en': 'Engleză',
    'fr': 'Franceză',
    'es': 'Spaniolă',
    'de': 'Germană',
    'it': 'Italiană',
    'ja': 'Japoneză',
    'hu': 'Maghiară',
    'ru': 'Rusă',
    'uk': 'Ucraineană',
    'pt': 'Portugheză',
  };
}
