import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:media_kit/media_kit.dart';
import 'package:media_kit_video/media_kit_video.dart';
import 'package:path_provider/path_provider.dart';

import '../../tv/tv_platform.dart';
import '../hls_master_playlist.dart';
import '../video_subtitles.dart';
import 'video_engine.dart';

/// The app's video player on Android (phone and TV) and the desktop:
/// libmpv, through media_kit, drawn by its `Video` widget.
///
/// Tuned to start fast and stay light:
/// - On Android the hardware decoder draws straight into the picture's
///   surface (`mediacodec_embed`), as ExoPlayer does, with no copy through
///   OpenGL.
/// - An HLS master is narrowed to one variant before libmpv sees it
///   ([HlsMasterPlaylist]): libmpv would otherwise fetch every variant
///   before playing the highest.
/// - The cache stays in memory, 30 s ahead, as the Apple TV app buffers.
class MpvVideoEngine implements VideoEngine {
  MpvVideoEngine(this._events);

  final VideoEngineEvents _events;
  Player? _player;
  VideoController? _controller;
  Future<void>? _prepared;
  final List<StreamSubscription<dynamic>> _subscriptions = [];

  /// Demuxer cache: 64 MB, double media_kit's default, so a live stream
  /// keeps its 30 s even at a high bit rate.
  static const int _bufferSizeBytes = 64 * 1024 * 1024;

  /// The tallest variant "Auto" picks: libmpv never adapts, so this is the
  /// quality for the whole video. 720p is sharp on a phone, even in full
  /// screen; a TV or a computer screen gets 1080p.
  static int get _autoMaxHeight =>
      TvPlatform.isAndroidTV || TvPlatform.isDesktop ? 1080 : 720;

  /// The media_kit controller its `Video` widget draws; null until
  /// [prepare].
  VideoController? get controller => _controller;

  // The media playing, to switch its variant.
  String? _url;
  bool _live = false;
  HlsMasterPlaylist? _master;
  int _generation = 0;
  File? _narrowedFile;
  int? _width;
  int? _height;
  bool _frameReported = false;

  @override
  Future<void> prepare() =>
      _prepared ??= _create().onError<Object>((e, st) {
        // A failed start must not poison later ones.
        _prepared = null;
        Error.throwWithStackTrace(e, st);
      });

  Future<void> _create() async {
    // Registers libmpv: only once a video plays, not at every launch.
    MediaKit.ensureInitialized();
    final player = Player(
      configuration: const PlayerConfiguration(
        bufferSize: _bufferSizeBytes,
        title: 'Radio Crestin',
      ),
    );
    _player = player;
    await _configure(player);
    _controller = VideoController(player, configuration: _output);
    _listen(player);
  }

  /// On Android, the hardware decoder renders into the surface itself.
  static VideoControllerConfiguration get _output => Platform.isAndroid
      ? const VideoControllerConfiguration(
          vo: 'mediacodec_embed',
          hwdec: 'mediacodec',
        )
      : const VideoControllerConfiguration();

  Future<void> _configure(Player player) => _set(player, const {
        // In memory: media_kit would write the stream to flash as it plays.
        'cache-on-disk': 'no',
        'cache': 'yes',
        'cache-secs': '30',
        // A small seek back after a stall plays from memory.
        'demuxer-max-back-bytes': '32MiB',
        // Play from the first decoded frame, not once the cache is full.
        'cache-pause-initial': 'no',
      });

  /// Sets libmpv's [properties], in order, without waiting on its core
  /// thread: a synchronous set blocks Android's main thread until libmpv
  /// answers, while libmpv's decoder may be waiting for that thread to draw
  /// (`packages/media_kit_video/PATCH.md`).
  static Future<void> _set(
    Player player,
    Map<String, String> properties,
  ) async {
    final platform = player.platform;
    if (platform is! NativePlayer) return;
    try {
      for (final MapEntry(:key, :value) in properties.entries) {
        await platform.command(['set', key, value]);
      }
    } catch (e) {
      debugPrint('MpvVideoEngine: setting $properties failed: $e');
    }
  }

  void _listen(Player player) {
    final stream = player.stream;
    _subscriptions.addAll([
      stream.position.listen(_events.onPosition),
      stream.duration.listen(_events.onDuration),
      stream.buffering.listen(_events.onBuffering),
      stream.playing.listen(_events.onPlaying),
      stream.completed.listen((done) {
        if (done) _events.onCompleted();
      }),
      stream.error.listen(_events.onError),
      // The decoder reports the picture's size once it decoded a frame.
      stream.width.listen((width) {
        _width = width;
        _reportFrame();
      }),
      stream.height.listen((height) {
        _height = height;
        _reportFrame();
      }),
      // Media that is not an HLS master offers libmpv's own tracks.
      stream.tracks.listen((tracks) {
        if (_master == null) _events.onVideoTracks(tracks.video);
        _events.onSubtitleTracks(tracks.subtitle);
      }),
      stream.track.listen((track) {
        if (_master == null) _events.onSelectedVideoTrack(track.video);
        _events.onSelectedSubtitle(track.subtitle);
      }),
      stream.subtitle.listen(_events.onSubtitleText),
    ]);
  }

  void _reportFrame() {
    if (_frameReported || (_width ?? 0) <= 0 || (_height ?? 0) <= 0) return;
    _frameReported = true;
    _events.onFirstFrame();
  }

  @override
  Future<void> open(
    String url, {
    required bool live,
    required bool play,
    Duration? startPosition,
  }) async {
    final generation = ++_generation;
    _url = url;
    _live = live;
    _master = null;
    _events.onVideoTracks(const []);
    _events.onSelectedVideoTrack(VideoTrack.auto());
    // The player and the master playlist, at the same time.
    final read = (await Future.wait([prepare(), _readMaster(url)]))[1]
        as _Master?;
    if (generation != _generation) return;
    final master = _master = read?.playlist;
    await _load(
      generation,
      master?.pick(maxHeight: _autoMaxHeight),
      play: play,
      start: live ? null : startPosition,
    );
    if (read == null || generation != _generation) return;
    _events.onVideoTracks(_tracksOf(read.playlist));
    // Once the media is loading: libmpv adds a subtitle to the file it has.
    _events.onSubtitleRenditions(read.subtitles);
  }

  /// Opens the current media in libmpv: [variant] alone when it is an HLS
  /// master, else as it is.
  Future<void> _load(
    int generation,
    HlsVariant? variant, {
    required bool play,
    Duration? start,
  }) async {
    final player = _player!;
    final url = _url!;
    final source = variant == null ? url : await _writeNarrowed(variant);
    if (source == null || generation != _generation) return;
    _width = null;
    _height = null;
    _frameReported = false;
    await _configureProbing(player, fast: _live || _isHls(url));
    await player.open(Media(source, start: start), play: play);
  }

  /// Joins a live or HLS stream after reading 1 s of it; other media
  /// (an MP4 file) is read in full first, for its exact length.
  Future<void> _configureProbing(Player player, {required bool fast}) =>
      _set(player, {
        'demuxer-lavf-analyzeduration': fast ? '1' : '0',
        'demuxer-lavf-probesize': fast ? '500000' : '5000000',
      });

  static bool _isHls(String url) =>
      Uri.tryParse(url)?.path.toLowerCase().endsWith('.m3u8') ?? false;

  static final _http = HttpClient()
    ..connectionTimeout = const Duration(seconds: 5);

  /// [url]'s master playlist and its WebVTT renditions, or null when it is
  /// not one (a media playlist, a file) or cannot be read: libmpv then
  /// opens [url] itself.
  static Future<_Master?> _readMaster(String url) async {
    if (!_isHls(url)) return null;
    try {
      final request = await _http.getUrl(Uri.parse(url));
      final response =
          await request.close().timeout(const Duration(seconds: 8));
      final text = await response
          .transform(utf8.decoder)
          .join()
          .timeout(const Duration(seconds: 8));
      if (response.statusCode != HttpStatus.ok) return null;
      // Its variants are relative to where a redirect took it.
      var base = Uri.parse(url);
      for (final redirect in response.redirects) {
        base = base.resolveUri(redirect.location);
      }
      final playlist = HlsMasterPlaylist.parse(base, text);
      if (playlist == null) return null;
      return (
        playlist: playlist,
        subtitles: VideoSubtitles.renditions(text, base),
      );
    } catch (e) {
      debugPrint('MpvVideoEngine: master playlist unreadable: $e');
      return null;
    }
  }

  /// Writes the master narrowed to [variant] where libmpv can open it;
  /// the previous one goes.
  Future<String?> _writeNarrowed(HlsVariant variant) async {
    try {
      final directory = await getTemporaryDirectory();
      final file = File('${directory.path}/video-$_generation.m3u8');
      await file.writeAsString(_master!.narrowedTo(variant), flush: true);
      final previous = _narrowedFile;
      _narrowedFile = file;
      if (previous != null && await previous.exists()) {
        await previous.delete();
      }
      return file.path;
    } catch (e) {
      debugPrint('MpvVideoEngine: narrowed master not written: $e');
      return _url;
    }
  }

  /// The qualities the master offers, one per variant the phone plays.
  static List<VideoTrack> _tracksOf(HlsMasterPlaylist master) => [
        VideoTrack.auto(),
        for (final (index, variant) in master.variants.indexed)
          if (variant.isWidelyPlayable && variant.height != null)
            VideoTrack('hls-$index', null, null,
                w: variant.width, h: variant.height, bitrate: variant.bandwidth),
      ];

  @override
  Future<void> setVideoTrack(VideoTrack track) async {
    final master = _master;
    final player = _player;
    if (player == null) return;
    if (master == null) {
      await player.setVideoTrack(track);
      return;
    }
    final variant = track.id == 'auto' || track.h == null
        ? master.pick(maxHeight: _autoMaxHeight)
        : master.closestTo(height: track.h!, bandwidth: track.bitrate);
    _events.onSelectedVideoTrack(track);
    // Another variant is another stream: open it where this one was.
    final playing = player.state.playing;
    final position = _live ? null : player.state.position;
    await _load(++_generation, variant, play: playing, start: position);
  }

  @override
  Future<void> setSubtitleTrack(SubtitleTrack track) async =>
      _player?.setSubtitleTrack(track);

  @override
  Future<void> play() async => _player?.play();

  @override
  Future<void> pause() async => _player?.pause();

  @override
  Future<void> seek(Duration position) async => _player?.seek(position);

  @override
  Future<void> stop() async {
    _generation++;
    _url = null;
    _master = null;
    await _player?.stop();
  }

  @override
  Future<void> setVolume(double volume) async =>
      _player?.setVolume(volume * 100.0);

  @override
  Future<void> dispose() async {
    for (final subscription in _subscriptions) {
      await subscription.cancel();
    }
    _subscriptions.clear();
    final player = _player;
    _player = null;
    _controller = null;
    _prepared = null;
    await player?.dispose();
  }
}

/// An HLS master as [MpvVideoEngine] read it: its variants, and its WebVTT
/// renditions, which libmpv's HLS reader leaves out.
typedef _Master = ({
  HlsMasterPlaylist playlist,
  List<SubtitleTrack> subtitles,
});
