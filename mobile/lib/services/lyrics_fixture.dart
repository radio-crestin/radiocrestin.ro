import 'package:flutter/foundation.dart';

import 'song_lyrics_service.dart';

/// Lyrics for every song in a debug build run with
/// `--dart-define=LYRICS_FIXTURE=synced` or `=plain`, to try the lyrics
/// screen before the API has any, as Apple TV's `-lyricsFixture`: Psalm 23
/// (Cornilescu, public domain), a line every four seconds, over and over.
abstract final class LyricsFixture {
  static const _mode = String.fromEnvironment('LYRICS_FIXTURE');

  static bool get isOn => kDebugMode && _mode.isNotEmpty;

  static SongLyrics? get lyrics => !isOn
      ? null
      : switch (_mode) {
          'synced' => SongLyrics(text: _plain, synced: _synced),
          'plain' => SongLyrics(text: _plain),
          _ => null,
        };

  static const _verses = [
    [
      'Domnul este Păstorul meu:',
      'nu voi duce lipsă de nimic.',
      'El mă paște în pășuni verzi',
      'și mă duce la ape de odihnă;',
      'îmi înviorează sufletul',
      'și mă povățuiește pe cărări drepte,',
      'din pricina Numelui Său.',
    ],
    [
      'Chiar dacă ar fi să umblu',
      'prin valea umbrei morții,',
      'nu mă tem de niciun rău,',
      'căci Tu ești cu mine.',
      'Toiagul și nuiaua Ta mă mângâie.',
    ],
    [
      'Tu îmi întinzi masa',
      'în fața potrivnicilor mei;',
      'îmi ungi capul cu untdelemn',
      'și paharul meu este plin de dă peste el.',
    ],
    [
      'Da, fericirea și îndurarea',
      'mă vor însoți în toate zilele vieții mele',
      'și voi locui în Casa Domnului',
      'până la sfârșitul zilelor mele.',
    ],
  ];

  static String get _plain =>
      _verses.map((verse) => verse.join('\n')).join('\n\n');

  /// Ten rounds of the psalm (a quarter of an hour) from 8 s, a line every
  /// 4 s and a pause of 4 s between verses: longer than a song.
  static List<LyricLine> get _synced {
    final lines = <LyricLine>[];
    var seconds = 8;
    for (var round = 0; round < 10; round++) {
      for (final verse in _verses) {
        for (final text in verse) {
          lines.add(LyricLine(at: Duration(seconds: seconds), text: text));
          seconds += 4;
        }
        lines.add(LyricLine(at: Duration(seconds: seconds), text: ''));
        seconds += 4;
      }
    }
    return lines;
  }
}
