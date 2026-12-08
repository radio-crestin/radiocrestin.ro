import 'dart:async';

import 'package:flutter_airplay/flutter_airplay.dart';
import 'package:media_kit/media_kit.dart' show SubtitleTrack, VideoTrack;

import 'video_engine.dart';

/// The app's video player on the iPhone: iOS's AVPlayer
/// ([NativeVideoPlayer]), drawn by [NativeVideoView], as the Apple TV app
/// plays video.
///
/// AVPlayer starts HLS at once, decodes in hardware, adapts its variant to
/// the network, and plays on an AirPlay device by itself when the listener
/// picks one. Events of an earlier [open], still on their way, are dropped
/// by their session.
class NativeVideoEngine implements VideoEngine {
  NativeVideoEngine(this._events);

  final VideoEngineEvents _events;
  final _player = NativeVideoPlayer.instance;
  final List<StreamSubscription<dynamic>> _subscriptions = [];

  /// The session of the media playing; 0 while none.
  int _session = 0;

  /// The variants by the id of the track standing for each.
  Map<String, NativeVideoQuality> _qualities = const {};
  NativeVideoState? _last;

  bool _isCurrent(int session) => _session != 0 && session == _session;

  @override
  Future<void> prepare() async {
    if (_subscriptions.isNotEmpty) return;
    _subscriptions.addAll([
      _player.states.listen(_onState),
      _player.firstFrames.listen((event) {
        if (_isCurrent(event.session)) _events.onFirstFrame();
      }),
      _player.errors.listen((event) {
        if (_isCurrent(event.session)) _events.onError(event.value);
      }),
      _player.completions.listen((session) {
        if (_isCurrent(session)) _events.onCompleted();
      }),
      _player.qualities.listen((event) {
        if (_isCurrent(event.session)) _onQualities(event.value);
      }),
    ]);
  }

  void _onState(NativeVideoState state) {
    if (!_isCurrent(state.session)) return;
    final last = _last;
    _last = state;
    if (last?.playing != state.playing) _events.onPlaying(state.playing);
    if (last?.buffering != state.buffering) {
      _events.onBuffering(state.buffering);
    }
    if (last?.duration != state.duration) _events.onDuration(state.duration);
    if (last?.external != state.external) _events.onExternal(state.external);
    _events.onPosition(state.position);
  }

  void _onQualities(List<NativeVideoQuality> qualities) {
    _qualities = {
      for (final q in qualities) 'native-${q.height}-${q.bitrate}': q,
    };
    _events.onVideoTracks([
      VideoTrack.auto(),
      for (final MapEntry(key: id, value: q) in _qualities.entries)
        VideoTrack(id, null, null,
            w: q.width, h: q.height, bitrate: q.bitrate.round()),
    ]);
  }

  @override
  Future<void> open(
    String url, {
    required bool live,
    required bool play,
    Duration? startPosition,
  }) async {
    await prepare();
    _last = null;
    _qualities = const {};
    _events.onVideoTracks(const []);
    _events.onSelectedVideoTrack(VideoTrack.auto());
    final started = _player.start(
      url,
      position: live ? Duration.zero : startPosition ?? Duration.zero,
      play: play,
      live: live,
    );
    // Its events may come before `start` answers.
    _session = _player.session;
    await started;
  }

  @override
  Future<void> setVideoTrack(VideoTrack track) async {
    await _player.setQuality(_qualities[track.id]);
    _events.onSelectedVideoTrack(track);
  }

  /// The phone offers no subtitles yet: none are reported, none shown.
  @override
  Future<void> setSubtitleTrack(SubtitleTrack track) async {}

  @override
  Future<void> play() => _player.play();

  @override
  Future<void> pause() => _player.pause();

  @override
  Future<void> seek(Duration position) => _player.seek(position);

  @override
  Future<void> stop() async {
    _session = 0;
    await _player.stop();
  }

  @override
  Future<void> setVolume(double volume) => _player.setVolume(volume);

  @override
  Future<void> dispose() async {
    await stop();
    for (final subscription in _subscriptions) {
      await subscription.cancel();
    }
    _subscriptions.clear();
  }
}
