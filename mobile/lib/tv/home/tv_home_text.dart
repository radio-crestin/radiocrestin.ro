import '../../types/Station.dart';

/// Whether a station is the one tuned in, and how it plays.
enum TvPlayback { notCurrent, playing, paused }

/// What a press on a station's card does on the home screen (Apple TV's
/// `StationPress`).
enum TvStationPress {
  /// Plays the station; the listener stays on the home screen.
  tuneIn,

  /// The current station, paused: it plays again.
  resume,

  /// Opens the player.
  openPlayer;

  /// A radio plays where the listener is, so changing the station takes
  /// one press; a press on the one that plays opens the player. A TV or a
  /// playlist station opens the player at once: its picture and its
  /// controls are there.
  static TvStationPress of(Station station, TvPlayback playback) {
    if (!_isRadio(station)) return openPlayer;
    return switch (playback) {
      TvPlayback.notCurrent => tuneIn,
      TvPlayback.paused => resume,
      TvPlayback.playing => openPlayer,
    };
  }
}

bool _isRadio(Station s) => !s.isTv && !s.isPlaylist;

/// The words of the home screen, as Apple TV says them (`HomeHeroText`).
abstract final class TvHomeText {
  /// The hero's status line: "SE AUDE ACUM · POST FAVORIT".
  static String status(
    Station station, {
    required TvPlayback playback,
    required bool isConnecting,
    required bool wasHeardLast,
    required bool isFavorite,
  }) {
    final state = switch (playback) {
      TvPlayback.playing when isConnecting => 'SE CONECTEAZĂ',
      TvPlayback.playing => 'SE AUDE ACUM',
      TvPlayback.paused => 'ÎN PAUZĂ',
      TvPlayback.notCurrent when wasHeardLast && station.isTv =>
        'VĂZUT ULTIMA DATĂ',
      TvPlayback.notCurrent when wasHeardLast => 'ASCULTAT ULTIMA DATĂ',
      TvPlayback.notCurrent when station.isTv => 'TV ÎN DIRECT',
      TvPlayback.notCurrent when station.isPlaylist => 'LISTĂ DE REDARE',
      TvPlayback.notCurrent => 'ÎN DIRECT',
    };
    return isFavorite ? '$state · POST FAVORIT' : state;
  }

  /// "26 de ascultători acum · General · Muzica".
  static String details(Station station, List<String> categories) {
    final listeners = (station.totalListeners as int?) ?? 0;
    return [
      if (listeners > 0)
        '${count(listeners, one: 'ascultător', many: 'ascultători')} acum',
      ...categories,
    ].join(' · ');
  }

  /// What the station plays: "Song · Artist" for a radio, its kind for a
  /// TV or a playlist.
  static String onAir(Station station) {
    if (!_isRadio(station)) return cardSubtitle(station);
    return [station.songTitle, station.songArtist]
        .where((s) => s.isNotEmpty)
        .join(' · ');
  }

  /// What a radio plays, as every Android TV screen shows it: the song and
  /// its artist, the artist over the song. Without a song (a station with
  /// no metadata) both lines stay empty, in their room, so nothing moves
  /// when a song starts or ends; the station's name is on its own line
  /// already (the user: "display the author above the song.. as that might
  /// miss sometimes so that it's not creating layout shift", and on Apple
  /// TV "when it's not displayed, display nothing").
  static ({String title, String artist}) song(Station station) {
    final title = station.songTitle.trim();
    if (title.isEmpty) return (title: '', artist: '');
    return (title: title, artist: station.songArtist.trim());
  }

  /// [text], or a space that keeps an empty line's height.
  static String keepsLine(String text) => text.isEmpty ? ' ' : text;

  /// The line under a card's name: the song (empty without one, [song]),
  /// or what a TV or a playlist is.
  static String cardSubtitle(Station station) {
    if (station.isTv) return 'Transmisiune live';
    if (station.isPlaylist) {
      final items = station.playlistItems.length;
      if (items == 0) return 'Listă de redare';
      return items == 1
          ? 'Listă de redare · o piesă'
          : 'Listă de redare · $items piese';
    }
    return song(station).title;
  }

  /// A count with its noun, as Romanian says it: "1 ascultător",
  /// "12 ascultători", "20 de ascultători".
  static String count(int n, {required String one, required String many}) {
    if (n == 1) return '1 $one';
    final lastTwo = n % 100;
    final takesDe = n >= 20 && (lastTwo == 0 || lastTwo >= 20);
    return takesDe ? '$n de $many' : '$n $many';
  }
}
