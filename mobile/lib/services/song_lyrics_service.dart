import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;

import '../constants.dart';
import '../types/Station.dart';
import 'lyrics_fixture.dart';

/// A song's lyrics from the API (`/api/v1/songs/<id>/lyrics/`): the words
/// to read and, when the song has them, its lines with the moment each is
/// sung, which the backend parses from LRC. Apple TV's `SongLyrics`.
@immutable
class SongLyrics {
  const SongLyrics({
    this.text,
    this.synced = const [],
    this.syncedToRecording = false,
  });

  factory SongLyrics.fromJson(Map<String, dynamic> json) {
    final synced = json['synced'];
    return SongLyrics(
      text: json['lyrics'] as String?,
      syncedToRecording: json['synced_to_recording'] == true,
      synced: [
        if (synced is List)
          for (final line in synced.whereType<Map<String, dynamic>>())
            if (line['time'] is num)
              LyricLine(
                at: Duration(
                    milliseconds: ((line['time'] as num) * 1000).round()),
                text: (line['text'] as String?)?.trim() ?? '',
              ),
      ],
    );
  }

  /// The plain words; null when the song has only synced ones.
  final String? text;

  /// The lines with their times, in order; empty without synced lyrics.
  final List<LyricLine> synced;

  /// Whether the lines' times count from the start of the recording the
  /// lyrics worker found ([Station.recordingStartedAt] says when it started
  /// on the station), not from an unknown version's start.
  final bool syncedToRecording;

  bool get isEmpty => (text ?? '').trim().isEmpty && synced.isEmpty;

  /// Its verses for reading: blocks of lines split at blank lines, from the
  /// plain words or, without them, from the synced lines.
  List<String> get verses {
    final plain = versesOf(text ?? '');
    if (plain.isNotEmpty) return plain;
    return versesOf(synced.map((line) => line.text).join('\n'));
  }

  static List<String> versesOf(String text) => text
      .replaceAll('\r\n', '\n')
      .split(RegExp(r'\n\s*\n'))
      .map((verse) => verse.trim())
      .where((verse) => verse.isNotEmpty)
      .toList();
}

/// One line of synced lyrics; an empty one is a pause in the singing.
@immutable
class LyricLine {
  const LyricLine({required this.at, required this.text});

  /// When it is sung, from the start of the song.
  final Duration at;
  final String text;
}

/// Which line of synced lyrics is being sung.
abstract final class LyricsTiming {
  /// When [lyrics]' times count from on the broadcast timeline: the
  /// recording's start where the lines were timed on it and the station's
  /// audio was matched to it, else the song's start in the metadata, which
  /// can be seconds off (a crossfade, a late title). Apple TV's
  /// `LyricsTiming.songStart(of:on:)`.
  static DateTime? songStart(SongLyrics lyrics, Station station) {
    final recordingStart = station.recordingStartedAt;
    if (lyrics.syncedToRecording && recordingStart != null) {
      return recordingStart;
    }
    return station.songStartedAt;
  }

  /// Seconds of [lyrics]' timeline each second of the station: the rate
  /// the station plays the recording at, when the lines count from its
  /// start ([songStart]), else 1.
  static double rate(SongLyrics lyrics, Station station) =>
      lyrics.syncedToRecording && station.recordingStartedAt != null
          ? station.recordingRate
          : 1;

  /// How far into the lines the listener is at [heardNow].
  static Duration elapsed(
    DateTime heardNow,
    DateTime songStart, [
    double rate = 1,
  ]) =>
      Duration(
        microseconds:
            (heardNow.difference(songStart).inMicroseconds * rate).round(),
      );

  /// The line sung [elapsed] into the song: the last one started by then.
  /// Null before the first line, during the introduction.
  static int? currentLine(Duration elapsed, List<LyricLine> lines) {
    final index = lines.lastIndexWhere((line) => line.at <= elapsed);
    return index < 0 ? null : index;
  }
}

/// A song's lyrics as the store has them.
sealed class LyricsEntry {
  const LyricsEntry();
}

class LyricsLoading extends LyricsEntry {
  const LyricsLoading();
}

class LyricsLoaded extends LyricsEntry {
  const LyricsLoaded(this.lyrics);

  final SongLyrics lyrics;
}

class LyricsFailed extends LyricsEntry {
  const LyricsFailed();
}

/// Loads lyrics by song id and keeps them for the session, as Apple TV's
/// `SongLyricsStore`: the player fetches a song's lyrics as soon as it
/// shows a song that has them, so the lyrics screen opens on them at once.
class SongLyricsStore extends ChangeNotifier {
  SongLyricsStore._();

  static final instance = SongLyricsStore._();

  static const _timeout = Duration(seconds: 10);

  final Map<int, LyricsEntry> _entries = {};

  /// Whether the song [station] plays has lyrics to show.
  static bool hasLyrics(Station station) {
    if (station.isPlaylist || station.isTv) return false;
    if (LyricsFixture.isOn) return station.songId > 0;
    return station.songHasLyrics;
  }

  /// The lyrics of [songId]: loading until the fetch answers.
  LyricsEntry entryFor(int songId) => _entries[songId] ?? const LyricsLoading();

  /// Fetches the song's lyrics unless they are loaded or loading; a failed
  /// fetch is tried again.
  Future<void> load(int songId) async {
    if (songId <= 0) return;
    switch (_entries[songId]) {
      case LyricsLoading() || LyricsLoaded():
        return;
      case LyricsFailed() || null:
        break;
    }
    _set(songId, const LyricsLoading());
    try {
      _set(songId, LyricsLoaded(await _fetch(songId)));
    } catch (e) {
      debugPrint('SongLyricsStore: lyrics of song $songId: $e');
      _set(songId, const LyricsFailed());
    }
  }

  void _set(int songId, LyricsEntry entry) {
    _entries[songId] = entry;
    notifyListeners();
  }

  static Future<SongLyrics> _fetch(int songId) async {
    final fixture = LyricsFixture.lyrics;
    if (fixture != null) return fixture;
    final url = Uri.parse('${CONSTANTS.API_BASE_URL}/songs/$songId/lyrics/');
    final response = await http.get(url).timeout(_timeout);
    if (response.statusCode != 200) {
      throw http.ClientException('HTTP ${response.statusCode}', url);
    }
    final body = jsonDecode(utf8.decode(response.bodyBytes));
    return SongLyrics.fromJson(body as Map<String, dynamic>);
  }
}
