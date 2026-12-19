import 'dart:async';
import 'dart:convert';
import 'dart:io' show HttpClient, HttpException, HttpStatus, Platform;

import 'package:flutter/foundation.dart';
import 'package:get_it/get_it.dart';
import 'package:media_kit/media_kit.dart';
import 'package:media_kit_video/media_kit_video.dart';
import 'package:rxdart/rxdart.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'video_engines/mpv_video_engine.dart';
import 'video_engines/native_video_engine.dart';
import 'video_engines/video_engine.dart';
import 'video_subtitles.dart';

/// The app's "video mode" player: TV channels and video playlist items,
/// their picture and sound from one player.
///
/// It plays through the platform's best engine: on the iPhone iOS's own
/// AVPlayer ([NativeVideoEngine], as the Apple TV app plays video, drawn
/// by `NativeVideoView`), elsewhere libmpv ([MpvVideoEngine], drawn by
/// media_kit's `Video`). The engine is made at the first video and kept:
/// [stop] keeps it, so the next video starts in the same player.
///
/// This service is deliberately unaware of `MediaItem`/`playbackState`: it
/// only plays pixels and audio and exposes playback streams.
/// `AppAudioHandler` maps them onto the notification and lock screen.
class VideoPlaybackService implements VideoEngineEvents {
  VideoPlaybackService() {
    _engine = usesNativeView ? NativeVideoEngine(this) : MpvVideoEngine(this);
  }

  late final VideoEngine _engine;
  bool _prepared = false;
  double _volume = 1.0;

  // Seeded so the UI/handler can subscribe before the first [open].
  final BehaviorSubject<Duration> _position =
      BehaviorSubject<Duration>.seeded(Duration.zero);
  final BehaviorSubject<Duration> _duration =
      BehaviorSubject<Duration>.seeded(Duration.zero);
  final BehaviorSubject<bool> _buffering = BehaviorSubject<bool>.seeded(false);
  final BehaviorSubject<bool> _playing = BehaviorSubject<bool>.seeded(false);
  final BehaviorSubject<bool> _completed = BehaviorSubject<bool>.seeded(false);
  final PublishSubject<String> _error = PublishSubject<String>();

  /// True once the CURRENT media shows a first frame (reset on every
  /// [open]). Drives the video→audio fallback watchdog: on a device that
  /// can't decode the stream this stays false, and the handler hands off
  /// to audio-only.
  final BehaviorSubject<bool> _hasFrame = BehaviorSubject<bool>.seeded(false);

  /// The current media's qualities (HLS variants), reset on every [open].
  final BehaviorSubject<List<VideoTrack>> _videoTracks =
      BehaviorSubject<List<VideoTrack>>.seeded(const []);

  /// The quality chosen (`auto` by default): the quality picker's check.
  final BehaviorSubject<VideoTrack> _selectedVideoTrack =
      BehaviorSubject<VideoTrack>.seeded(const VideoTrack('auto', null, null));

  /// The subtitles the current media carries, reset on every [open], and
  /// the one shown ([SubtitleTrack.no] for none).
  final BehaviorSubject<List<SubtitleTrack>> _subtitleTracks =
      BehaviorSubject<List<SubtitleTrack>>.seeded(const []);
  final BehaviorSubject<SubtitleTrack> _selectedSubtitle =
      BehaviorSubject<SubtitleTrack>.seeded(SubtitleTrack.no());
  final BehaviorSubject<List<String>> _subtitleLines =
      BehaviorSubject<List<String>>.seeded(const []);

  /// The video's own subtitle tracks, and its HLS master's WebVTT ones.
  List<SubtitleTrack> _embeddedSubtitles = const [];
  List<SubtitleTrack> _subtitleRenditions = const [];

  /// True while the video plays on an AirPlay device (an Apple TV).
  final BehaviorSubject<bool> _onAirPlay = BehaviorSubject<bool>.seeded(false);

  /// The media last opened, until [stop].
  String? _url;

  // ── Public state ──────────────────────────────────────────────────────────

  /// Whether the picture is iOS's own view (`NativeVideoView`) rather than
  /// media_kit's `Video` with [controller].
  bool get usesNativeView => Platform.isIOS;

  /// Whether the engine has been made.
  bool get isInitialized => _prepared;

  /// The media last opened, until [stop].
  String? get url => _url;

  /// The media_kit controller for the UI's `Video(controller: ...)`; null
  /// until [ensureInitialized], and always on the iPhone.
  VideoController? get controller => switch (_engine) {
        final MpvVideoEngine mpv => mpv.controller,
        _ => null,
      };

  Duration get position => _position.value;
  Duration get duration => _duration.value;
  bool get isPlaying => _playing.value;
  bool get isBuffering => _buffering.value;

  /// Current playback position (VOD). Fires continuously while playing.
  Stream<Duration> get positionStream => _position.stream;

  /// Total media duration; `Duration.zero` for live streams.
  Stream<Duration> get durationStream => _duration.stream;

  /// True while the decoder is waiting on data.
  Stream<bool> get bufferingStream => _buffering.stream;

  /// True while actively playing, false when paused.
  Stream<bool> get playingStream => _playing.stream;

  /// Emits `true` once when the media reaches its end (VOD auto-advance).
  Stream<bool> get completedStream => _completed.stream;

  /// Emits an error message when playback fails.
  Stream<String> get errorStream => _error.stream;

  /// Emits `true` once the CURRENT media shows a first frame (reset to
  /// `false` on every [open]). See [_hasFrame].
  Stream<bool> get hasFrameStream => _hasFrame.stream;

  /// Whether the current media has shown a first frame yet.
  bool get hasRenderedFrame => _hasFrame.value;

  /// True while the video plays on an AirPlay device (an Apple TV) rather
  /// than on the phone.
  Stream<bool> get onAirPlayStream => _onAirPlay.stream;
  bool get isOnAirPlay => _onAirPlay.value;

  /// The current media's qualities.
  Stream<List<VideoTrack>> get videoTracksStream => _videoTracks.stream;
  List<VideoTrack> get videoTracks => _videoTracks.value;

  /// The quality chosen.
  Stream<VideoTrack> get selectedVideoTrackStream => _selectedVideoTrack.stream;
  VideoTrack get selectedVideoTrack => _selectedVideoTrack.value;

  /// Plays [track] (pass [VideoTrack.auto] for the engine's choice).
  Future<void> setVideoQuality(VideoTrack track) async {
    final subtitle = _selectedSubtitle.value;
    await _engine.setVideoTrack(track);
    // libmpv opens another quality as another stream: the subtitles shown
    // come along again.
    if (!VideoSubtitles.isShown(subtitle)) return;
    _selectedSubtitle.add(subtitle);
    unawaited(_show(subtitle));
  }

  // ── Subtitles ───────────────────────────────────────────────────────────

  /// The subtitles the current media carries.
  Stream<List<SubtitleTrack>> get subtitleTracksStream =>
      _subtitleTracks.stream;
  List<SubtitleTrack> get subtitleTracks => _subtitleTracks.value;

  /// The subtitle lines on screen now, each once: an HLS stream's WebVTT
  /// repeats a cue that spans two segments, and libmpv shows both.
  Stream<List<String>> get subtitleLinesStream => _subtitleLines.stream;

  /// The subtitles shown ([SubtitleTrack.no] for none).
  Stream<SubtitleTrack> get selectedSubtitleStream => _selectedSubtitle.stream;
  SubtitleTrack get selectedSubtitle => _selectedSubtitle.value;

  /// Shows [track] ([SubtitleTrack.no] for none) and keeps the choice for
  /// the next videos ([VideoSubtitles]).
  Future<void> setSubtitles(SubtitleTrack track) async {
    _selectedSubtitle.add(track);
    await VideoSubtitles.save(_prefs, track);
    await _show(track);
  }

  /// Gives the engine [track], read whole when it can be
  /// ([_wholeIfFinished]).
  Future<void> _show(SubtitleTrack track) async {
    final url = _url;
    final shown = await _wholeIfFinished(track);
    if (_url != url || _selectedSubtitle.value != track) return;
    try {
      await _engine.setSubtitleTrack(shown);
    } catch (e) {
      debugPrint('VideoPlaybackService: subtitles not shown: $e');
    }
  }

  /// [track] as one WebVTT document when it is a finished video's HLS
  /// rendition ([VideoSubtitles.wholeWebVtt]), so its lines show wherever
  /// the video plays from; otherwise, or when it can't be read, [track].
  Future<SubtitleTrack> _wholeIfFinished(SubtitleTrack track) async {
    if (!track.uri || !track.id.endsWith('.m3u8')) return track;
    try {
      final whole = await _readingText((fetch) =>
          VideoSubtitles.wholeWebVtt(Uri.parse(track.id), fetch));
      if (whole == null) return track;
      return SubtitleTrack.data(whole,
          title: track.title, language: track.language);
    } catch (e) {
      debugPrint('VideoPlaybackService: subtitles not read whole: $e');
      return track;
    }
  }

  /// Runs [read] with a fetch of text over HTTP whose connections are kept
  /// and reused (a subtitle rendition is a hundred small files).
  static Future<T> _readingText<T>(
    Future<T> Function(Future<String> Function(Uri) fetch) read,
  ) async {
    // Long enough for the process's first TLS handshake, which first loads
    // the system's certificates.
    final client = HttpClient()
      ..connectionTimeout = const Duration(seconds: 15);
    try {
      return await read((uri) async {
        final response = await (await client.getUrl(uri)).close();
        if (response.statusCode != HttpStatus.ok) {
          throw HttpException('HTTP ${response.statusCode}', uri: uri);
        }
        return response.transform(utf8.decoder).join();
      });
    } finally {
      client.close();
    }
  }

  static SharedPreferences? get _prefs =>
      GetIt.instance.isRegistered<SharedPreferences>()
          ? GetIt.instance<SharedPreferences>()
          : null;

  /// Lists the renditions and the video's own tracks; a new media's saved
  /// choice applies once its first subtitles come.
  void _publishSubtitles() {
    final tracks = [..._subtitleRenditions, ..._embeddedSubtitles];
    final isNew = _subtitleTracks.value.isEmpty && tracks.isNotEmpty;
    _subtitleTracks.add(tracks);
    if (!isNew) return;
    final saved = VideoSubtitles.savedChoice(_prefs, tracks);
    if (saved == null) return;
    _selectedSubtitle.add(saved);
    unawaited(_show(saved));
  }

  void _resetSubtitles() {
    _embeddedSubtitles = const [];
    _subtitleRenditions = const [];
    _subtitleTracks.add(const []);
    _selectedSubtitle.add(SubtitleTrack.no());
  }

  // ── Lifecycle ───────────────────────────────────────────────────────────

  /// Makes the engine, once; [open] does it too. Every caller shares it:
  /// the video surfaces call this from `build()` while [open] may still be
  /// making it. Answers the media_kit controller (null on the iPhone).
  Future<VideoController?> ensureInitialized() async {
    await _engine.prepare();
    _prepared = true;
    return controller;
  }

  /// Opens [url] and (by default) starts playing. [live] marks a live
  /// stream, without a timeline. [startPosition] starts on-demand media
  /// there (to carry its position across a background handoff).
  Future<void> open(
    String url, {
    bool live = false,
    bool autoPlay = true,
    Duration? startPosition,
  }) async {
    _url = url;
    _completed.add(false);
    // The new media has no frame yet: the fallback watchdog re-arms.
    _hasFrame.add(false);
    _resetSubtitles();
    await ensureInitialized();
    await _engine.open(url,
        live: live, play: autoPlay, startPosition: startPosition);
    // Engines keep the volume across media; be sure anyway.
    await _engine.setVolume(_volume);
  }

  Future<void> play() => _engine.play();

  Future<void> pause() => _engine.pause();

  Future<void> seek(Duration position) => _engine.seek(position);

  /// Stops playback and clears the current media, but keeps the engine
  /// (and its picture) for a fast next [open].
  Future<void> stop() async {
    _completed.add(false);
    _url = null;
    // No media, no frame: the next one's fallback watchdog must arm.
    if (_hasFrame.value) _hasFrame.add(false);
    if (_onAirPlay.value) _onAirPlay.add(false);
    if (!_prepared) return;
    await _engine.stop();
    if (_playing.value) _playing.add(false);
  }

  /// Sets volume in the 0..1 range.
  Future<void> setVolume(double volume) async {
    _volume = volume.clamp(0.0, 1.0);
    if (_prepared) await _engine.setVolume(_volume);
  }

  /// Fully tears down native resources. After this the service must be
  /// re-created.
  Future<void> dispose() async {
    await _engine.dispose();
    await _position.close();
    await _duration.close();
    await _buffering.close();
    await _playing.close();
    await _completed.close();
    await _error.close();
    await _hasFrame.close();
    await _videoTracks.close();
    await _selectedVideoTrack.close();
    await _subtitleTracks.close();
    await _selectedSubtitle.close();
    await _subtitleLines.close();
    await _onAirPlay.close();
  }

  // ── What the engine reports ──────────────────────────────────────────────

  @override
  void onPosition(Duration position) => _position.add(position);

  @override
  void onDuration(Duration duration) => _duration.add(duration);

  @override
  void onBuffering(bool buffering) => _buffering.add(buffering);

  @override
  void onPlaying(bool playing) => _playing.add(playing);

  @override
  void onCompleted() => _completed.add(true);

  @override
  void onError(String message) => _error.add(message);

  @override
  void onFirstFrame() {
    if (!_hasFrame.value) _hasFrame.add(true);
  }

  /// Keeps the current media's variants: while it switches to a chosen
  /// quality, libmpv reports a list without them, which would hide the
  /// quality picker, and the way back to "Auto", for good. [open] resets
  /// the list for the next media.
  @override
  void onVideoTracks(List<VideoTrack> tracks) {
    final hasVariants = tracks.any((t) => t.id != 'auto' && t.id != 'no');
    if (tracks.isEmpty || hasVariants || _videoTracks.value.isEmpty) {
      _videoTracks.add(tracks);
    }
  }

  @override
  void onSelectedVideoTrack(VideoTrack track) => _selectedVideoTrack.add(track);

  @override
  void onSubtitleTracks(List<SubtitleTrack> tracks) {
    _embeddedSubtitles = VideoSubtitles.choosable(tracks)
        // A rendition loaded from its playlist shows up here too.
        .where((t) => !_subtitleRenditions
            .any((r) => r.language == t.language || r.title == t.title))
        .toList();
    _publishSubtitles();
  }

  /// libmpv's pick, when it is one of the listed tracks: a rendition
  /// loaded from its playlist comes back under a number of its own.
  @override
  void onSelectedSubtitle(SubtitleTrack track) {
    if (_selectedSubtitle.value.uri) return;
    if (track.id == 'no' || _embeddedSubtitles.contains(track)) {
      _selectedSubtitle.add(track);
    }
  }

  @override
  void onSubtitleRenditions(List<SubtitleTrack> renditions) {
    _subtitleRenditions = renditions;
    if (renditions.isNotEmpty) _publishSubtitles();
  }

  @override
  void onSubtitleText(List<String> texts) => _subtitleLines.add({
        for (final text in texts)
          for (final line in text.split('\n'))
            if (line.trim().isNotEmpty) line.trim(),
      }.toList());

  @override
  void onExternal(bool external) {
    if (_onAirPlay.value != external) _onAirPlay.add(external);
  }
}
