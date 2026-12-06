import 'dart:async';

import 'package:audio_service/audio_service.dart';
import 'package:flutter/foundation.dart';
import 'package:get_it/get_it.dart';

import '../../appAudioHandler.dart';
import '../../services/playlist_controller.dart';
import '../../services/song_history_service.dart';
import '../../services/song_like_service.dart';
import '../../services/song_lyrics_service.dart';
import '../../services/station_data_service.dart';
import '../../types/Station.dart';
import '../../types/playlist_item.dart';
import '../home/tv_home_text.dart';

/// A song the station played before the one on now.
@immutable
class TvRecentSong {
  const TvRecentSong({
    required this.title,
    required this.artist,
    required this.startedAt,
    this.thumbnailUrl,
  });

  final String title;
  final String artist;
  final DateTime startedAt;
  final String? thumbnailUrl;
}

/// What the Android TV player shows, from the app's streams: the station
/// and its song (the one the listener hears, as the rest of the app shows
/// it), the playback, the favorite, the song's like, the playlist, and the
/// station's recent songs.
class TvPlayerModel extends ChangeNotifier {
  TvPlayerModel() {
    station = _audio.currentStation.valueOrNull;
    favorites = _data.favoriteStationSlugs.value;
    _readPlayback(_audio.playbackState.value);
    isVideoMode = _audio.isVideoMode.value;
    youtubeItem = _playlist.youtubeRequest.valueOrNull;
    playlistItems = _playlist.items.value;
    playlistIndex = _playlist.currentIndex.value;
    _readLike();
    _loadRecentSongs();
    _prefetchLyrics();
    _on(_audio.currentStation.stream, (Station? s) {
      station = s;
      _readLike();
      _loadRecentSongs();
      _prefetchLyrics();
    });
    _on(_data.favoriteStationSlugs.stream, (List<String> f) => favorites = f);
    _on(_audio.isVideoMode.stream, (bool v) => isVideoMode = v);
    _on(_playlist.youtubeRequest.stream, (PlaylistItem? i) => youtubeItem = i);
    _on(_playlist.items.stream, (List<PlaylistItem> i) => playlistItems = i);
    _on(_playlist.currentIndex.stream, (int i) => playlistIndex = i);
    _subscriptions.add(_audio.playbackState.stream.listen((state) {
      final before = (isPlaying, isLoading);
      _readPlayback(state);
      // Video mode re-emits at every position tick: notify on a change.
      if (before != (isPlaying, isLoading)) notifyListeners();
    }));
  }

  final _audio = GetIt.instance<AppAudioHandler>();
  final _data = GetIt.instance<StationDataService>();
  final _playlist = GetIt.instance<PlaylistController>();
  final List<StreamSubscription<Object?>> _subscriptions = [];

  Station? station;
  List<String> favorites = const [];
  bool isPlaying = false;
  bool isLoading = false;
  bool isVideoMode = false;
  PlaylistItem? youtubeItem;
  List<PlaylistItem> playlistItems = const [];
  int playlistIndex = -1;

  /// The song's like: 1 liked, -1 disliked, 0 neither.
  int like = 0;

  /// The station's songs before the one on now, newest first; null while
  /// they load.
  List<TvRecentSong>? recentSongs;
  (String, int)? _recentFor;
  int _recentLoads = 0;

  /// Set from a press on play until the stream settles, so the button
  /// turns to pause at once (the phone's optimistic play button).
  bool _pressedPlay = false;

  void _on<T>(Stream<T> stream, void Function(T) apply) {
    _subscriptions.add(stream.listen((value) {
      apply(value);
      notifyListeners();
    }));
  }

  void _readPlayback(PlaybackState state) {
    isPlaying = state.playing;
    isLoading = state.processingState == AudioProcessingState.loading ||
        state.processingState == AudioProcessingState.buffering;
    if (isPlaying || !isLoading) _pressedPlay = isPlaying && _pressedPlay;
  }

  bool get isFavorite => station != null && favorites.contains(station!.slug);

  /// Pause shows while the audio plays or is on its way.
  bool get showsPause => isPlaying || isLoading || _pressedPlay;

  /// The spinner in the play button while the station connects.
  bool get isConnecting => isLoading || (_pressedPlay && !isPlaying);

  bool get isPlaylist => station?.isPlaylist ?? false;

  PlaylistItem? get playlistItem =>
      playlistIndex >= 0 && playlistIndex < playlistItems.length
          ? playlistItems[playlistIndex]
          : null;

  void togglePlayback() {
    if (showsPause) {
      _pressedPlay = false;
      _audio.pause();
    } else {
      _pressedPlay = true;
      _audio.play();
    }
    notifyListeners();
  }

  void toggleFavorite() => _audio.customAction('toggleFavorite');

  Future<void> toggleLike() => _rate('likeSong');

  Future<void> toggleDislike() => _rate('dislikeSong');

  Future<void> _rate(String action) async {
    await _audio.customAction(action);
    _readLike();
    notifyListeners();
  }

  /// Whether the song heard has lyrics: the lyrics button shows.
  bool get hasLyrics {
    final s = station;
    return s != null && SongLyricsStore.hasLyrics(s);
  }

  /// Fetches the heard song's lyrics as soon as its button shows, so they
  /// open at once.
  void _prefetchLyrics() {
    if (hasLyrics) unawaited(SongLyricsStore.instance.load(station!.songId));
  }

  void _readLike() {
    final s = station;
    like = s == null
        ? 0
        : GetIt.instance<SongLikeService>().getLikeStatus(s.songId);
  }

  /// The instant the listener hears now on the station: the buffer setting
  /// keeps the radio behind live, and the songs' times follow it.
  DateTime heardNow() {
    final s = station;
    return s == null ? DateTime.now() : _data.playedCutoffFor(s.id as int);
  }

  /// Loads the station's last songs, again once it plays another song or
  /// another station is on.
  void _loadRecentSongs() {
    final s = station;
    if (s == null || s.isPlaylist) {
      recentSongs = null;
      return;
    }
    final String slug = s.slug;
    final key = (slug, s.songId);
    if (key == _recentFor) return;
    if (slug != _recentFor?.$1) recentSongs = null;
    _recentFor = key;
    final load = ++_recentLoads;
    SongHistoryService.fetchHistory(slug).then((history) {
      if (load != _recentLoads || _disposed) return;
      var heard = SongHistoryService.playedBefore(
          history?.history ?? const [], heardNow());
      // The songs before the one shown, as Apple TV's `SongTimeline.before`:
      // never the shown one, nor one after it.
      final shown = heard.indexWhere((item) => item.songId == s.songId);
      if (shown >= 0) heard = heard.sublist(shown + 1);
      recentSongs = [
        for (final item in heard.take(12))
          TvRecentSong(
            title: item.displaySongName ?? '',
            artist: item.displayArtistName ?? '',
            startedAt: item.dateTime,
            thumbnailUrl: item.songThumbnailUrl,
          ),
      ];
      notifyListeners();
    });
  }

  bool _disposed = false;

  @override
  void dispose() {
    _disposed = true;
    for (final s in _subscriptions) {
      s.cancel();
    }
    super.dispose();
  }
}

/// "acum 4 min", "acum 2 ore": how long ago a song started, as Apple TV's
/// `SongAge`, from the instant the listener hears now.
String tvSongAge(DateTime start, DateTime heardNow) {
  final minutes = heardNow.difference(start).inMinutes;
  if (minutes < 1) return 'acum';
  if (minutes < 60) return 'acum $minutes min';
  final hours = minutes ~/ 60;
  if (hours < 24) {
    return 'acum ${TvHomeText.count(hours, one: 'oră', many: 'ore')}';
  }
  return 'acum ${TvHomeText.count(hours ~/ 24, one: 'zi', many: 'zile')}';
}
