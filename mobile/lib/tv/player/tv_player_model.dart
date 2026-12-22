import 'dart:async';

import 'package:audio_service/audio_service.dart';
import 'package:flutter/foundation.dart';
import 'package:get_it/get_it.dart';
import 'package:media_kit/media_kit.dart' show SubtitleTrack;

import '../../appAudioHandler.dart';
import '../../services/playlist_controller.dart';
import '../../services/song_like_service.dart';
import '../../services/song_lyrics_service.dart';
import '../../services/station_data_service.dart';
import '../../services/video_playback_service.dart';
import '../../services/video_subtitles.dart';
import '../../types/Station.dart';
import '../../types/playlist_item.dart';
import '../home/tv_home_text.dart';
import '../tv_playback_steps.dart';
import 'tv_recent_songs.dart';

export 'tv_recent_songs.dart' show TvRecentSong;

/// What the Android TV player shows, from the app's streams: the station
/// and its song (the one the listener hears, as the rest of the app shows
/// it), the playback, the favorite, the song's like, the playlist, and the
/// station's recent songs.
///
/// A station picked on the TV shows from the press on, before the player
/// has it ([TvPlaybackSteps.tuning]): its lines, its picture, and pause
/// with the spinner; what the player still holds of the last station (its
/// video, its playlist) waits until then.
class TvPlayerModel extends ChangeNotifier {
  TvPlayerModel() {
    // A new screen starts from what the player has.
    TvPlaybackSteps.tuned();
    _current = _audio.currentStation.valueOrNull;
    favorites = _data.favoriteStationSlugs.value;
    _readPlayback(_audio.playbackState.value);
    _isVideoMode = _audio.isVideoMode.value;
    _youtubeItem = _playlist.youtubeRequest.valueOrNull;
    _playlistItems = _playlist.items.value;
    _playlistIndex = _playlist.currentIndex.value;
    subtitleTracks = _video.subtitleTracks;
    selectedSubtitle = _video.selectedSubtitle;
    _stationChanged();
    _on(_audio.currentStation.stream, (Station? s) {
      _current = s;
      // The station picked has come: [_onTuning] goes on from there.
      if (s != null && TvPlaybackSteps.tuning.value?.id == s.id) {
        TvPlaybackSteps.tuned();
        return;
      }
      _stationChanged();
    });
    TvPlaybackSteps.tuning.addListener(_onTuning);
    _on(_data.favoriteStationSlugs.stream, (List<String> f) => favorites = f);
    _on(_audio.isVideoMode.stream, (bool v) => _isVideoMode = v);
    _on(_playlist.youtubeRequest.stream, (PlaylistItem? i) => _youtubeItem = i);
    _on(_playlist.items.stream, (List<PlaylistItem> i) => _playlistItems = i);
    _on(_playlist.currentIndex.stream, (int i) => _playlistIndex = i);
    _on(_video.subtitleTracksStream,
        (List<SubtitleTrack> t) => subtitleTracks = t);
    _on(_video.selectedSubtitleStream,
        (SubtitleTrack t) => selectedSubtitle = t);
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
  VideoPlaybackService get _video => _audio.videoService;
  final List<StreamSubscription<Object?>> _subscriptions = [];

  /// The station the player has.
  Station? _current;

  /// A station was picked and the player is getting to it.
  bool get isTuning => TvPlaybackSteps.picked != null;

  /// The station shown: the one picked, else the one the player has.
  Station? get station => TvPlaybackSteps.picked ?? _current;

  List<String> favorites = const [];
  bool isPlaying = false;
  bool isLoading = false;

  bool _isVideoMode = false;
  PlaylistItem? _youtubeItem;
  List<PlaylistItem> _playlistItems = const [];
  int _playlistIndex = -1;

  /// The station shown plays as a video, its picture behind the page.
  bool get isVideoMode => !isTuning && _isVideoMode;

  /// A YouTube clip of the station shown, whose card stands in for the
  /// page's lines.
  PlaylistItem? get youtubeItem => isTuning ? null : _youtubeItem;

  /// The items of the station shown, when it is a playlist.
  List<PlaylistItem> get playlistItems => isTuning ? const [] : _playlistItems;
  int get playlistIndex => isTuning ? -1 : _playlistIndex;

  void _onTuning() {
    _stationChanged();
    notifyListeners();
  }

  /// Another station shows: its like, its recent songs, its lyrics.
  void _stationChanged() {
    _readLike();
    _loadRecentSongs();
    _prefetchLyrics();
  }

  /// The stations before and after the one shown, as previous and next go:
  /// their pictures load ahead, so either shows at once.
  List<Station> get neighbours {
    final String? slug = station?.slug;
    if (slug == null) return const [];
    return {
      _data.getNextStation(slug),
      _data.getPreviousStation(slug),
    }.whereType<Station>().where((s) => s.slug != slug).toList();
  }

  /// The subtitles the video carries, and the one shown.
  List<SubtitleTrack> subtitleTracks = const [];
  SubtitleTrack selectedSubtitle = SubtitleTrack.no();

  /// A video plays with subtitles to choose from.
  bool get hasSubtitles => isVideoMode && subtitleTracks.isNotEmpty;

  /// Subtitles show over the video.
  bool get showsSubtitles =>
      hasSubtitles && VideoSubtitles.isShown(selectedSubtitle);

  /// The song's like: 1 liked, -1 disliked, 0 neither.
  int like = 0;

  /// The station's songs before the one heard, paged back as the list
  /// asks ([loadOlderSongs]).
  late final _recent = TvRecentSongs(heardNow: heardNow)
    ..addListener(notifyListeners);

  /// The station's songs before the one on now, newest first; null while
  /// they load.
  List<TvRecentSong>? get recentSongs => _recent.songs;

  /// An older hour of songs is on its way.
  bool get isLoadingOlderSongs => _recent.isLoadingOlder;

  /// Going further down the songs can bring older ones.
  bool get hasOlderSongs => _recent.hasOlder;

  /// Adds the hour of songs before the oldest shown, if there is one.
  void loadOlderSongs() => unawaited(_recent.loadOlder());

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
  bool get showsPause => isTuning || isPlaying || isLoading || _pressedPlay;

  /// The spinner in the play button while the station connects.
  bool get isConnecting =>
      isTuning || isLoading || (_pressedPlay && !isPlaying);

  bool get isPlaylist => station?.isPlaylist ?? false;

  PlaylistItem? get playlistItem =>
      playlistIndex >= 0 && playlistIndex < playlistItems.length
          ? playlistItems[playlistIndex]
          : null;

  void togglePlayback() {
    if (showsPause) {
      _pressedPlay = false;
      // A pause also ends a station change on its way.
      TvPlaybackSteps.tuned();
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

  /// Whether the song heard has lyrics, for the playing screen.
  bool get hasLyrics {
    final s = station;
    return s != null && SongLyricsStore.hasLyrics(s);
  }

  /// Fetches the heard song's lyrics while its station page shows, so the
  /// playing screen has them at once (Apple TV's `LyricsToggle.preload`).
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
    final radio = s == null || s.isPlaylist ? null : s;
    _recent.show(radio?.slug as String?, radio?.songId ?? -1);
  }

  @override
  void dispose() {
    TvPlaybackSteps.tuning.removeListener(_onTuning);
    _recent.dispose();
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
