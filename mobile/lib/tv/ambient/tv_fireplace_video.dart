import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:media_kit/media_kit.dart';
import 'package:media_kit_video/media_kit_video.dart';

import '../../services/hls_master_playlist.dart';
import 'tv_video_quality.dart';

/// The fire's picture: one muted media_kit player looping the fire's
/// video, behind the screens ([TvFireplace]).
///
/// It loops a file kept on this TV or, while that file downloads, the
/// fire's HLS stream ([openStream]). The file then takes the stream's (or
/// an older file's) place where the loop starts again ([showFile]), so
/// nothing jumps and
/// no black frame shows: a few seconds before the stream's loop ends, a
/// second player opens the file, paused on its first frame and drawn
/// under the stream ([incoming]); the stream stops looping and holds its
/// last frame; at its end the file plays from frame 0, which the video's
/// last frame leads into, and the stream goes. Until then two decoders
/// run, for those few seconds only.
///
/// The hardware decoder draws straight into the picture's surface
/// (`mediacodec_embed`), as the app's video stations do
/// (`MpvVideoEngine`): HEVC Main 10, 4K included, plays without a copy
/// through OpenGL.
class TvFireplaceVideo {
  TvFireplaceVideo({required this.onChange});

  /// What plays, or what the backdrop draws, changed.
  final VoidCallback onChange;

  /// How long before the stream's loop ends the file's player opens.
  static const _opensAhead = Duration(seconds: 6);

  /// The least time a file's player needs to show its first frame.
  static const _firstFrameTime = Duration(seconds: 2);

  /// A stream that stalls this long, while the file waits, gives way to
  /// the file at once: it would only hold a frozen picture.
  static const _stallLimit = Duration(seconds: 1);

  Player? _player;
  VideoController? _controller;
  String? _source;
  bool _isStream = false;
  bool _onScreen = false;
  _Incoming? _incoming;

  /// A file whose player could not show its first frame beside the
  /// stream's (a TV with one hardware decoder): it takes the stream's
  /// place once the fire is off screen.
  String? _waitingFile;

  /// Moves on whenever what plays changes, so a switch on its way stops.
  int _generation = 0;

  /// What the backdrop draws.
  VideoController? get controller => _controller;

  /// The file's picture, under [controller], while it waits for the
  /// stream's loop to end.
  VideoController? get incoming => _incoming?.controller;

  /// The file playing now.
  String? get file => _isStream ? null : _source;

  /// The stream playing now (its variant's media playlist).
  String? get stream => _isStream ? _source : null;

  /// Shows [hlsUrl] at the variant of [quality] (or the sharpest H.264 one
  /// up to 1080p), once its picture comes: false when it does not within
  /// 10 s (offline, a server error), and nothing changed.
  Future<bool> openStream(String hlsUrl, {TvVideoQuality? quality}) async {
    final token = ++_generation;
    final variant = await _variantOf(hlsUrl, quality);
    if (variant == null || token != _generation) return false;
    Player? player;
    try {
      final (opened, controller) = await _open(variant, stream: true);
      player = opened;
      if (await _hasPicture(opened) && token == _generation) {
        _install(opened, controller, variant, isStream: true);
        return true;
      }
    } catch (e) {
      debugPrint('TvFireplaceVideo: the stream did not open: $e');
    }
    unawaited(player?.dispose());
    return false;
  }

  /// Plays [path] in place of what plays: at once while the fire is off
  /// screen or nothing plays, else where the current loop ends. Returns
  /// once it plays, or once another change took its place.
  Future<void> showFile(String path) async {
    if (file == path) return;
    final token = ++_generation;
    _dropIncoming();
    _waitingFile = null;
    final current = _player;
    if (current == null || !_onScreen) {
      final (player, controller) = await _open(path, stream: false);
      if (token != _generation) return unawaited(player.dispose());
      return _install(player, controller, path, isStream: false);
    }
    await _switchAtLoopEnd(token, current, path);
  }

  /// The fire is on screen, or not: it plays only then. Off screen, a file
  /// waiting for the stream's loop to end takes its place at once.
  void setOnScreen(bool onScreen) {
    _onScreen = onScreen;
    if (!onScreen) {
      if (_incoming != null) scheduleMicrotask(_completeSwitch);
      if (_waitingFile case final waiting?) {
        _waitingFile = null;
        unawaited(showFile(waiting));
      }
    }
    _applyOnScreen();
  }

  /// Closes the players, after the backdrop's fade.
  void close() {
    _generation++;
    _waitingFile = null;
    final players = [_player, _incoming?.player];
    _incoming = null;
    _player = null;
    _controller = null;
    _source = null;
    _isStream = false;
    onChange();
    tvDisposePlayersLater(players);
  }

  /// At once, with the app.
  void dispose() {
    _generation++;
    unawaited(_player?.dispose());
    unawaited(_incoming?.player.dispose());
  }

  void _install(
    Player player,
    VideoController controller,
    String source, {
    required bool isStream,
  }) {
    final before = _player;
    _player = player;
    _controller = controller;
    _source = source;
    _isStream = isStream;
    _applyOnScreen();
    onChange();
    tvDisposePlayersLater([before]);
  }

  void _applyOnScreen() {
    final player = _player;
    // A stream that ended for a switch must not start again.
    if (player == null || player.state.completed) return;
    if (_onScreen != player.state.playing) {
      unawaited(_onScreen ? player.play() : player.pause());
    }
  }

  // MARK: - The switch at the loop's end

  Future<void> _switchAtLoopEnd(int token, Player current, String path) async {
    _stalledSince = null;
    // A switch given up before this one may have stopped its loop.
    if (!current.state.completed) {
      await current.setPlaylistMode(PlaylistMode.single);
    }
    await _waitWhile(
      token,
      () => !_endsSoon(current) && !_stalls(current),
      limit: const Duration(minutes: 2),
    );
    if (token != _generation) return;
    final (player, controller) = await _open(path, stream: false);
    if (token != _generation) return unawaited(player.dispose());
    _incoming = _Incoming(player, controller, path);
    onChange();
    final drawn = await _firstFrame(controller);
    // The decoder tells the picture's size a moment before its frame is on
    // the surface.
    if (drawn) await Future<void>.delayed(const Duration(milliseconds: 500));
    if (token != _generation) return;
    if (!drawn && _onScreen) {
      debugPrint(
        'TvFireplaceVideo: no picture beside the stream; '
        'the file waits until the fire is off screen',
      );
      _dropIncoming();
      _waitingFile = path;
      return onChange();
    }
    if (_onScreen && !_stalls(current)) {
      await current.setPlaylistMode(PlaylistMode.none);
      await _untilEnded(token, current);
    }
    if (token == _generation) _completeSwitch();
  }

  /// The loop ends in a few seconds, time enough for the file's first
  /// frame; or it is that short, or its length is unknown.
  static bool _endsSoon(Player player) {
    if (player.state.completed) return true;
    final duration = player.state.duration;
    if (duration < _opensAhead * 2) return true;
    final left = duration - player.state.position;
    return left <= _opensAhead && left >= _firstFrameTime;
  }

  /// When the stream started to wait for its data, while a file waits.
  DateTime? _stalledSince;

  /// [player] has waited for its data for a while: frozen, it gives way at
  /// once. Asked every quarter second.
  bool _stalls(Player player) {
    final now = DateTime.now();
    final since =
        _stalledSince = player.state.buffering ? _stalledSince ?? now : null;
    return since != null && now.difference(since) > _stallLimit;
  }

  /// Until [player] ended its loop (holding its last frame), stalled, or
  /// the fire went off screen.
  Future<void> _untilEnded(int token, Player player) async {
    final ended = Completer<void>();
    void end() => ended.isCompleted ? null : ended.complete();
    final subscription = player.stream.completed.listen((done) {
      if (done) end();
    });
    final limit = DateTime.now()
        .add(player.state.duration - player.state.position)
        .add(const Duration(seconds: 10));
    final poll = Timer.periodic(const Duration(milliseconds: 250), (_) {
      final over = DateTime.now().isAfter(limit);
      if (_stalls(player) || !_onScreen || token != _generation || over) {
        end();
      }
    });
    if (player.state.completed) end();
    await ended.future;
    poll.cancel();
    await subscription.cancel();
  }

  /// The file's player takes the stream's place: it plays from its first
  /// frame, drawn already, and the stream goes.
  void _completeSwitch() {
    final incoming = _incoming;
    if (incoming == null) return;
    _incoming = null;
    _generation++;
    _install(
      incoming.player,
      incoming.controller,
      incoming.path,
      isStream: false,
    );
  }

  void _dropIncoming() {
    final incoming = _incoming;
    if (incoming == null) return;
    _incoming = null;
    tvDisposePlayersLater([incoming.player]);
  }

  /// Checks [waits] every quarter second, until it is false, the fire is
  /// off screen, [token] is stale or [limit] passed.
  Future<void> _waitWhile(
    int token,
    bool Function() waits, {
    required Duration limit,
  }) async {
    final until = DateTime.now().add(limit);
    while (token == _generation &&
        _onScreen &&
        waits() &&
        DateTime.now().isBefore(until)) {
      await Future<void>.delayed(const Duration(milliseconds: 250));
    }
  }

  static Future<bool> _firstFrame(VideoController controller) async {
    try {
      await controller.waitUntilFirstFrameRendered.timeout(
        const Duration(seconds: 5),
      );
      return true;
    } catch (_) {
      return false;
    }
  }

  // MARK: - Players

  static VideoControllerConfiguration get _output => Platform.isAndroid
      ? const VideoControllerConfiguration(
          vo: 'mediacodec_embed',
          hwdec: 'mediacodec',
        )
      : const VideoControllerConfiguration();

  /// A muted player looping [source], paused on its first frame, and what
  /// draws it.
  static Future<(Player, VideoController)> _open(
    String source, {
    required bool stream,
  }) async {
    final player = Player(
      configuration: const PlayerConfiguration(title: 'Radio Crestin'),
    );
    final controller = VideoController(player, configuration: _output);
    await _set(player, {
      // In memory: media_kit would write the stream to flash.
      'cache-on-disk': 'no',
      if (stream) ...{
        // 10 s ahead: a fire put out holds no more of it.
        'cache-secs': '10',
        // Plays after reading a second of it.
        'demuxer-lavf-analyzeduration': '1',
        'demuxer-lavf-probesize': '500000',
      },
    });
    await player.setVolume(0);
    await player.setPlaylistMode(PlaylistMode.single);
    final media = stream ? source : Uri.file(source).toString();
    await player.open(Media(media), play: false);
    return (player, controller);
  }

  /// Sets libmpv's [properties] without waiting on its core thread (see
  /// `MpvVideoEngine._set`).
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
      debugPrint('TvFireplaceVideo: setting $properties failed: $e');
    }
  }

  /// Whether [player]'s picture came within 10 s: the decoder knows its
  /// size once it decoded a frame.
  static Future<bool> _hasPicture(Player player) async {
    if ((player.state.width ?? 0) > 0) return true;
    try {
      await player.stream.width
          .firstWhere((width) => (width ?? 0) > 0)
          .timeout(const Duration(seconds: 10));
      return true;
    } catch (_) {
      return false;
    }
  }

  // MARK: - The stream's variant

  static final _http = HttpClient()
    ..connectionTimeout = const Duration(seconds: 5);

  /// The media playlist to stream: [hlsUrl]'s variant of [quality] (by its
  /// codecs and height, else its name), else its sharpest H.264 one up to
  /// 1080p, which every TV decodes; [hlsUrl] itself when it is no master.
  /// Null when it cannot be read.
  static Future<String?> _variantOf(
    String hlsUrl,
    TvVideoQuality? quality,
  ) async {
    try {
      final request = await _http.getUrl(Uri.parse(hlsUrl));
      final response = await request.close().timeout(
            const Duration(seconds: 8),
          );
      final text = await response
          .transform(utf8.decoder)
          .join()
          .timeout(const Duration(seconds: 8));
      if (response.statusCode != HttpStatus.ok) return null;
      var base = Uri.parse(hlsUrl);
      for (final redirect in response.redirects) {
        base = base.resolveUri(redirect.location);
      }
      final master = HlsMasterPlaylist.parse(base, text);
      if (master == null) return hlsUrl;
      return (_variantFor(master, quality) ?? master.pick(maxHeight: 1080))
          .uri
          .toString();
    } catch (e) {
      debugPrint('TvFireplaceVideo: no stream: $e');
      return null;
    }
  }

  static HlsVariant? _variantFor(
    HlsMasterPlaylist master,
    TvVideoQuality? quality,
  ) {
    if (quality == null) return null;
    return master.variants
            .where(
              (v) => v.codecs == quality.codecs && v.height == quality.height,
            )
            .firstOrNull ??
        master.variants
            .where(
              (v) => v.uri.pathSegments.lastOrNull == '${quality.name}.m3u8',
            )
            .firstOrNull;
  }
}

/// The file's player, opened under the stream until its loop ends.
class _Incoming {
  _Incoming(this.player, this.controller, this.path);

  final Player player;
  final VideoController controller;
  final String path;
}

/// A muted player looping [file], paused: the fire's crackle.
Future<Player> tvLoopPlayer(String file) async {
  final player = Player(
    configuration: const PlayerConfiguration(title: 'Radio Crestin'),
  );
  await player.setVolume(0);
  await player.setPlaylistMode(PlaylistMode.single);
  await player.open(Media(Uri.file(file).toString()), play: false);
  return player;
}

/// Pauses [players] now and disposes of them after the backdrop's fade
/// (0.8 s), which may still show them.
void tvDisposePlayersLater(List<Player?> players) {
  if (players.every((player) => player == null)) return;
  for (final player in players) {
    unawaited(player?.pause());
  }
  Timer(const Duration(seconds: 2), () {
    for (final player in players) {
      unawaited(player?.dispose());
    }
  });
}
