import 'dart:async';
import 'dart:convert';
import 'dart:io' show HttpClient, HttpException, HttpStatus, Platform;

import 'package:flutter/foundation.dart';
import 'package:flutter_airplay/flutter_airplay.dart';
import 'package:get_it/get_it.dart';
import 'package:media_kit/media_kit.dart';
import 'package:media_kit_video/media_kit_video.dart';
import 'package:rxdart/rxdart.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'video_subtitles.dart';

/// Wraps a single media_kit ([Player] + [VideoController]) for the app's
/// "video mode": TV channels and video playlist items played with perfect
/// audio+video sync via libmpv.
///
/// Created lazily (the first [ensureInitialized]/[open]) and kept alive for
/// reuse; [stop] halts playback without tearing down the texture so switching
/// items is fast, while [dispose] fully releases native resources.
///
/// The buffering is tuned to mirror the just_audio path's philosophy (generous
/// forward + back cache) so a network blip during video playback doesn't stall
/// the picture — see [_configureBuffering].
///
/// This service is deliberately unaware of `MediaItem`/`playbackState`: it only
/// plays pixels and audio and exposes playback streams. [AppAudioHandler] is
/// responsible for mapping these events onto the notification/lock-screen.
///
/// On iPhone, while the audio goes to an AirPlay device (an Apple TV), the
/// video plays there instead, picture and sound, through iOS's AVPlayer
/// ([AirPlayVideoOutput]): libmpv draws into a Flutter texture, which
/// AirPlay can't carry, so only its sound would reach the TV. libmpv stops
/// meanwhile, and the streams and controls follow the AirPlay player.
class VideoPlaybackService {
  VideoPlaybackService();

  Player? _player;
  VideoController? _controller;
  Future<VideoController>? _initFuture;
  final List<StreamSubscription<dynamic>> _subs = [];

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

  /// True once the decoder has produced a first video frame for the CURRENT
  /// media (reset on every [open]). Drives the video→audio fallback watchdog:
  /// on a platform that can't decode the codec (e.g. libmpv on the iOS
  /// simulator) this stays false while the picture buffers forever, so the
  /// handler can hand off to audio-only. Derived from the player's width/height
  /// streams — non-null positive dimensions mean a frame was decoded.
  final BehaviorSubject<bool> _hasFrame = BehaviorSubject<bool>.seeded(false);
  int? _lastWidth;
  int? _lastHeight;

  /// Available video tracks (HLS variants) for the CURRENT media, reset on every
  /// [open]. libmpv exposes each variant as a [VideoTrack] with `w`/`h` once it
  /// has probed the master, so the UI can offer a quality picker.
  final BehaviorSubject<List<VideoTrack>> _videoTracks =
      BehaviorSubject<List<VideoTrack>>.seeded(const []);

  /// The currently selected video track (`auto` by default). Drives the quality
  /// picker's checkmark.
  final BehaviorSubject<VideoTrack> _selectedVideoTrack =
      BehaviorSubject<VideoTrack>.seeded(const VideoTrack('auto', null, null));

  /// The subtitles the current media carries, reset on every [open], and
  /// the one shown ([SubtitleTrack.no] for none).
  final BehaviorSubject<List<SubtitleTrack>> _subtitleTracks =
      BehaviorSubject<List<SubtitleTrack>>.seeded(const []);
  final BehaviorSubject<SubtitleTrack> _selectedSubtitle =
      BehaviorSubject<SubtitleTrack>.seeded(SubtitleTrack.no());

  /// The media last opened, to move it to AirPlay and back.
  String? _url;
  bool _live = false;

  /// True while the video plays on an AirPlay device ([AirPlayVideoOutput]).
  final BehaviorSubject<bool> _onAirPlay = BehaviorSubject<bool>.seeded(false);

  /// Demuxer cache size (bytes). 64 MB — double media_kit's 32 MB default so a
  /// live TV stream keeps several seconds of video buffered against jitter.
  static const int _bufferSizeBytes = 64 * 1024 * 1024;

  // ── Public state ──────────────────────────────────────────────────────────

  /// Whether the underlying player has been created.
  bool get isInitialized => _player != null;

  /// The video output controller for the UI's `Video(controller: ...)` widget.
  /// Null until [ensureInitialized]/[open] has run.
  VideoController? get controller => _controller;

  // On AirPlay libmpv is stopped: the AirPlay player's state is in the
  // subjects (_onAirPlayState).
  Duration get position => _onAirPlay.value
      ? _position.value
      : _player?.state.position ?? Duration.zero;
  Duration get duration => _onAirPlay.value
      ? _duration.value
      : _player?.state.duration ?? Duration.zero;
  bool get isPlaying =>
      _onAirPlay.value ? _playing.value : _player?.state.playing ?? false;
  bool get isBuffering =>
      _onAirPlay.value ? _buffering.value : _player?.state.buffering ?? false;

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

  /// Emits a libmpv error string when playback fails.
  Stream<String> get errorStream => _error.stream;

  /// Emits `true` once the CURRENT media renders a first video frame (reset to
  /// `false` on every [open]). See [_hasFrame].
  Stream<bool> get hasFrameStream => _hasFrame.stream;

  /// Whether the current media has rendered a first video frame yet.
  bool get hasRenderedFrame => _hasFrame.value;

  /// True while the video plays on an AirPlay device (an Apple TV) rather
  /// than on the phone.
  Stream<bool> get onAirPlayStream => _onAirPlay.stream;
  bool get isOnAirPlay => _onAirPlay.value;

  /// Available video tracks (HLS variants) for the current media.
  Stream<List<VideoTrack>> get videoTracksStream => _videoTracks.stream;
  List<VideoTrack> get videoTracks => _videoTracks.value;

  /// The currently selected video track.
  Stream<VideoTrack> get selectedVideoTrackStream => _selectedVideoTrack.stream;
  VideoTrack get selectedVideoTrack => _selectedVideoTrack.value;

  /// The subtitles the current media carries.
  Stream<List<SubtitleTrack>> get subtitleTracksStream =>
      _subtitleTracks.stream;
  List<SubtitleTrack> get subtitleTracks => _subtitleTracks.value;

  /// The subtitle lines on screen now, each once: an HLS stream's WebVTT
  /// repeats a cue that spans two segments, and libmpv shows both.
  Stream<List<String>> get subtitleLinesStream => _subtitleLines.stream;
  final BehaviorSubject<List<String>> _subtitleLines =
      BehaviorSubject<List<String>>.seeded(const []);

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

  /// Gives libmpv [track], read whole when it can be ([_wholeIfFinished]).
  Future<void> _show(SubtitleTrack track) async {
    final url = _url;
    final shown = await _wholeIfFinished(track);
    if (_url != url || _selectedSubtitle.value != track) return;
    try {
      await _player?.setSubtitleTrack(shown);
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

  /// A new media's subtitles: the saved choice applies once they come.
  void _onSubtitleTracks(List<SubtitleTrack> all) {
    _embeddedSubtitles = VideoSubtitles.choosable(all)
        // A rendition loaded from its playlist shows up here too.
        .where((t) => !_subtitleRenditions
            .any((r) => r.language == t.language || r.title == t.title))
        .toList();
    _publishSubtitles();
  }

  /// The video's own subtitle tracks, and its HLS master's WebVTT ones.
  List<SubtitleTrack> _embeddedSubtitles = const [];
  List<SubtitleTrack> _subtitleRenditions = const [];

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

  /// libmpv's pick, when it is one of the listed tracks: a rendition
  /// loaded from its playlist comes back under a number of its own.
  void _onSelectedSubtitle(SubtitleTrack track) {
    if (_selectedSubtitle.value.uri) return;
    if (track.id == 'no' || _embeddedSubtitles.contains(track)) {
      _selectedSubtitle.add(track);
    }
  }

  /// Reads [url]'s HLS master for its WebVTT renditions: libmpv's HLS
  /// reader leaves them out. Best-effort; a media playlist has none.
  Future<void> _loadSubtitleRenditions(String url) async {
    _subtitleRenditions = const [];
    final uri = Uri.tryParse(url);
    if (uri == null || !uri.path.endsWith('.m3u8')) return;
    try {
      final master = await _readingText((fetch) => fetch(uri));
      if (_url != url) return;
      _subtitleRenditions = VideoSubtitles.renditions(master, uri);
      if (_subtitleRenditions.isNotEmpty) _publishSubtitles();
    } catch (e) {
      debugPrint('VideoPlaybackService: subtitles not read: $e');
    }
  }

  /// Selects [track] for output (pass [VideoTrack.auto] for adaptive quality).
  Future<void> setVideoQuality(VideoTrack track) async {
    if (_onAirPlay.value) {
      await AirPlayVideoOutput.instance.setQuality(_airPlayQualities[track.id]);
    } else {
      await _player?.setVideoTrack(track);
    }
    _selectedVideoTrack.add(track);
  }

  /// The AirPlay stream's variants, by the id of the track standing for
  /// each in [videoTracks].
  Map<String, AirPlayVideoQuality> _airPlayQualities = const {};

  // ── Lifecycle ───────────────────────────────────────────────────────────

  /// Lazily creates the [Player] + [VideoController] and wires its streams.
  /// Idempotent — safe to call before every [open].
  ///
  /// Every caller shares one in-flight [Future]: the video surfaces call this
  /// from `build()` while [open] may still be awaiting the first init, and a
  /// second concurrent init would create (and leak) another libmpv player.
  /// The stable instance also keeps `FutureBuilder` from resubscribing on
  /// every parent rebuild.
  Future<VideoController> ensureInitialized() =>
      _initFuture ??= _createController().onError<Object>((e, st) {
        // A failed init must not poison later calls: allow a retry.
        _initFuture = null;
        Error.throwWithStackTrace(e, st);
      });

  Future<VideoController> _createController() async {
    // media_kit must be initialized once before any Player is constructed.
    // This is the single init point (main.dart defers to here), so it runs on
    // first video use rather than at startup. Timed so the deferred cost is
    // visible in logs.
    final initSw = Stopwatch()..start();
    MediaKit.ensureInitialized();
    initSw.stop();
    debugPrint('VideoPlaybackService: MediaKit.ensureInitialized() took '
        '${initSw.elapsedMilliseconds}ms (deferred to first video)');

    final player = Player(
      configuration: const PlayerConfiguration(
        bufferSize: _bufferSizeBytes,
        // 'video' matches the app's use — libmpv keeps video decoding warm.
        title: 'Radio Crestin',
      ),
    );
    _player = player;
    await _configureBuffering(player);

    final controller = VideoController(player);
    _controller = controller;

    // On AirPlay these come from the AirPlay player (_onAirPlayState).
    _subs.add(player.stream.position.listen(_fromPhone(_position)));
    _subs.add(player.stream.duration.listen(_fromPhone(_duration)));
    _subs.add(player.stream.buffering.listen(_fromPhone(_buffering)));
    _subs.add(player.stream.playing.listen(_fromPhone(_playing)));
    _subs.add(player.stream.completed.listen(_fromPhone(_completed)));
    _subs.add(player.stream.error.listen((e) {
      debugPrint('VideoPlaybackService: player error: $e');
      _error.add(e);
    }));
    // First-frame detection: the decoder reports the video's pixel dimensions
    // only once it has actually decoded a frame. Track both and flip [_hasFrame]
    // when they are known & positive. On the iOS simulator libmpv never decodes
    // the frame, so these never arrive and the fallback watchdog fires.
    _subs.add(player.stream.width.listen((w) {
      _lastWidth = w;
      _recomputeHasFrame();
    }));
    _subs.add(player.stream.height.listen((h) {
      _lastHeight = h;
      _recomputeHasFrame();
    }));
    // Available/selected video tracks for the quality picker. HLS variants show
    // up here (each with its own width/height) once libmpv probes the master.
    _subs.add(player.stream.tracks.listen((t) {
      _onVideoTracks(t.video);
      _onSubtitleTracks(t.subtitle);
    }));
    _subs.add(player.stream.subtitle.listen((texts) => _subtitleLines.add({
          for (final text in texts)
            for (final line in text.split('\n'))
              if (line.trim().isNotEmpty) line.trim(),
        }.toList())));
    _subs.add(player.stream.track.listen((t) {
      _selectedVideoTrack.add(t.video);
      _onSelectedSubtitle(t.subtitle);
    }));
    _watchAirPlay();

    return controller;
  }

  /// Passes libmpv's events on to [subject] while the phone plays.
  void Function(T) _fromPhone<T>(BehaviorSubject<T> subject) =>
      (value) {
        if (!_onAirPlay.value) subject.add(value);
      };

  // ── AirPlay ─────────────────────────────────────────────────────────────

  /// Whether the audio goes to an AirPlay device now.
  bool get _airPlayRouteActive {
    if (!Platform.isIOS) return false;
    try {
      return AirPlayRouteState.instance.isActive;
    } catch (_) {
      return false;
    }
  }

  /// Moves the video to the AirPlay device when the listener picks one, and
  /// back to the phone when they leave it.
  void _watchAirPlay() {
    if (!Platform.isIOS) return;
    try {
      _subs.add(AirPlayRouteState.instance.isActiveStream.listen((active) {
        if (active && !_onAirPlay.value && _url != null) {
          unawaited(_moveToAirPlay());
        } else if (!active && _onAirPlay.value) {
          unawaited(_moveToPhone());
        }
      }));
      _subs.add(AirPlayVideoOutput.instance.states.listen(_onAirPlayState));
      _subs.add(
          AirPlayVideoOutput.instance.qualities.listen(_onAirPlayQualities));
      _subs.add(AirPlayVideoOutput.instance.completions.listen((session) {
        if (_onAirPlay.value &&
            session == AirPlayVideoOutput.instance.session) {
          _completed.add(true);
        }
      }));
    } catch (e) {
      debugPrint('VideoPlaybackService: AirPlay unavailable: $e');
    }
  }

  Future<void> _moveToAirPlay() async {
    final player = _player;
    final url = _url;
    if (player == null || url == null) return;
    final play = player.state.playing;
    final position = _live ? Duration.zero : player.state.position;
    debugPrint('VideoPlaybackService: to AirPlay at $position');
    await _startOnAirPlay(url, position: position, play: play);
    // The phone draws nothing meanwhile: no decoding, no download.
    await player.stop();
  }

  Future<void> _startOnAirPlay(
    String url, {
    required Duration position,
    required bool play,
  }) async {
    _onAirPlay.add(true);
    _videoTracks.add(const []);
    _selectedVideoTrack.add(VideoTrack.auto());
    _subtitleTracks.add(const []);
    _embeddedSubtitles = const [];
    _airPlayQualities = const {};
    // The TV shows the picture: the video-to-audio fallback must not fire.
    _hasFrame.add(true);
    _playing.add(play);
    await AirPlayVideoOutput.instance.start(url, position: position, play: play);
  }

  Future<void> _moveToPhone() async {
    final url = _url;
    final play = _playing.value;
    final position = await AirPlayVideoOutput.instance.stop();
    _onAirPlay.add(false);
    debugPrint('VideoPlaybackService: back to the phone at $position');
    if (url == null) return;
    // A live stream starts again at its live edge.
    await _openOnPhone(url,
        live: _live, autoPlay: play, startPosition: _live ? null : position);
  }

  /// Offers the AirPlay stream's variants in the quality picker, as
  /// libmpv's tracks are on the phone.
  void _onAirPlayQualities(List<AirPlayVideoQuality> qualities) {
    if (!_onAirPlay.value) return;
    _airPlayQualities = {
      for (final q in qualities) 'airplay-${q.height}-${q.bitrate}': q,
    };
    _videoTracks.add([
      for (final entry in _airPlayQualities.entries)
        VideoTrack(entry.key, null, null,
            w: entry.value.width, h: entry.value.height),
    ]);
  }

  void _onAirPlayState(AirPlayVideoState state) {
    // A state still queued from the media before is not this one's.
    if (!_onAirPlay.value ||
        state.session != AirPlayVideoOutput.instance.session) {
      return;
    }
    if (_playing.value != state.playing) _playing.add(state.playing);
    if (_buffering.value != state.buffering) _buffering.add(state.buffering);
    if (_duration.value != state.duration) _duration.add(state.duration);
    _position.add(state.position);
  }

  /// Keeps the current media's variants: while it switches to a chosen
  /// quality, libmpv reports a list without them, which would hide the
  /// quality selector, and the way back to "Auto", for good. [open] resets
  /// the list for the next media.
  void _onVideoTracks(List<VideoTrack> tracks) {
    final hasVariants = tracks.any((t) => t.id != 'auto' && t.id != 'no');
    if (hasVariants || _videoTracks.value.isEmpty) _videoTracks.add(tracks);
  }

  void _recomputeHasFrame() {
    final has = (_lastWidth ?? 0) > 0 && (_lastHeight ?? 0) > 0;
    if (has && !_hasFrame.value) _hasFrame.add(true);
  }

  /// Applies generous forward/back cache via libmpv, mirroring the just_audio
  /// tuning (minBuffer 50s / forward 60s). Best-effort — properties are only
  /// available on the native (libmpv) backend and are wrapped in try/catch so
  /// a web/unsupported backend degrades gracefully.
  Future<void> _configureBuffering(Player player) async {
    final platform = player.platform;
    if (platform is! NativePlayer) return;
    try {
      await platform.setProperty('cache', 'yes');
      // Seconds of media to keep buffered ahead — matches Darwin's 60s.
      await platform.setProperty('cache-secs', '60');
      // Forward demuxer cache (in addition to bufferSize above).
      await platform.setProperty('demuxer-max-bytes', '64MiB');
      // Back cache so a small seek-back after a live-edge stall is instant.
      await platform.setProperty('demuxer-max-back-bytes', '32MiB');
      // Fast-start (join speed): begin playback as soon as the decoder has a
      // frame instead of waiting for the cache to fill first. This is libmpv's
      // default, set explicitly to lock the instant-start intent for live TV.
      // Code-verified only — the iOS simulator can't decode video, so this
      // path is not measurable on the test rig.
      await platform.setProperty('cache-pause-initial', 'no');
    } catch (e) {
      debugPrint('VideoPlaybackService: buffering config failed: $e');
    }
  }

  /// Tunes libmpv's libavformat probing per [open]. A live HLS master (the
  /// Apple bipbop test carries ~24 variants + alt audio/captions) otherwise
  /// spends seconds probing every variant before the first frame; capping the
  /// analyze duration and probe size — and starting at the live edge — makes it
  /// join almost instantly. VOD is reset to generous defaults so full-file
  /// probing (accurate duration/seek) is never sacrificed. Must run BEFORE
  /// [Player.open] since these only take effect at demuxer init.
  Future<void> _configureProbing(Player player, bool live) async {
    final platform = player.platform;
    if (platform is! NativePlayer) return;
    try {
      if (live) {
        // Analyze ~1s of the stream and probe at most 500 KB before playing.
        await platform.setProperty('demuxer-lavf-analyzeduration', '1');
        await platform.setProperty('demuxer-lavf-probesize', '500000');
        // Start at the live edge (last segment) rather than the playlist start.
        await platform.setProperty(
            'demuxer-lavf-o', 'live_start_index=-1');
      } else {
        // Restore libav defaults so VOD duration/seek stay fully accurate.
        await platform.setProperty('demuxer-lavf-analyzeduration', '0');
        await platform.setProperty('demuxer-lavf-probesize', '5000000');
        await platform.setProperty('demuxer-lavf-o', '');
      }
    } catch (e) {
      debugPrint('VideoPlaybackService: probing config failed: $e');
    }
  }

  /// Opens [url] and (by default) starts playing. [live] marks the media as a
  /// live stream so no VOD timeline is exposed. [startPosition] seeks a VOD
  /// item after load (used to carry position across a background handoff).
  Future<void> open(
    String url, {
    bool live = false,
    bool autoPlay = true,
    Duration? startPosition,
  }) async {
    await ensureInitialized();
    _url = url;
    _live = live;
    if (_airPlayRouteActive) {
      _completed.add(false);
      _videoTracks.add(const []);
      _selectedVideoTrack.add(VideoTrack.auto());
      _subtitleTracks.add(const []);
      _embeddedSubtitles = const [];
      await _player?.stop();
      await _startOnAirPlay(url,
          position: live ? Duration.zero : startPosition ?? Duration.zero,
          play: autoPlay);
      return;
    }
    if (_onAirPlay.value) {
      _onAirPlay.add(false);
      await AirPlayVideoOutput.instance.stop();
    }
    await _openOnPhone(url,
        live: live, autoPlay: autoPlay, startPosition: startPosition);
  }

  /// Opens [url] in libmpv, on the phone.
  Future<void> _openOnPhone(
    String url, {
    required bool live,
    required bool autoPlay,
    Duration? startPosition,
  }) async {
    final player = _player!;
    _completed.add(false);
    // Reset first-frame tracking for the new media so the watchdog re-arms.
    _lastWidth = null;
    _lastHeight = null;
    _hasFrame.add(false);
    // Reset the quality picker for the new media (tracks arrive after open).
    _videoTracks.add(const []);
    _selectedVideoTrack.add(VideoTrack.auto());
    _subtitleTracks.add(const []);
    _embeddedSubtitles = const [];
    // Scope demuxer probing to this open so a live master (many HLS variants)
    // starts fast, without leaving the tighter limits set for a later VOD.
    await _configureProbing(player, live);
    _selectedSubtitle.add(SubtitleTrack.no());
    unawaited(_loadSubtitleRenditions(url));
    await player.open(Media(url), play: autoPlay);
    // Re-apply the volume across media changes (libmpv keeps it, but be safe).
    await player.setVolume(_volume * 100.0);
    if (!live && startPosition != null && startPosition > Duration.zero) {
      // Seek after open; libmpv accepts a seek queued right after load.
      await player.seek(startPosition);
    }
  }

  Future<void> play() async => _onAirPlay.value
      ? AirPlayVideoOutput.instance.play()
      : _player?.play();

  Future<void> pause() async => _onAirPlay.value
      ? AirPlayVideoOutput.instance.pause()
      : _player?.pause();

  /// Stops playback and clears the current media, but keeps the player and
  /// video texture alive for a fast subsequent [open].
  Future<void> stop() async {
    _completed.add(false);
    _url = null;
    if (_onAirPlay.value) {
      _onAirPlay.add(false);
      _playing.add(false);
      await AirPlayVideoOutput.instance.stop();
    }
    await _player?.stop();
  }

  Future<void> seek(Duration position) async => _onAirPlay.value
      ? AirPlayVideoOutput.instance.seek(position)
      : _player?.seek(position);

  /// Sets volume in the 0..1 range (media_kit uses 0..100 internally).
  Future<void> setVolume(double volume) async {
    _volume = volume.clamp(0.0, 1.0);
    await _player?.setVolume(_volume * 100.0);
  }

  /// Fully tears down native resources. After this the service must be
  /// re-created; call [ensureInitialized] again to reuse.
  Future<void> dispose() async {
    for (final s in _subs) {
      await s.cancel();
    }
    _subs.clear();
    final player = _player;
    _player = null;
    _controller = null;
    _initFuture = null;
    if (player != null) {
      await player.dispose();
    }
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
}
