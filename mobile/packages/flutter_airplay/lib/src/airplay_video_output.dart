import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';

/// What the AirPlay video player reports.
@immutable
class AirPlayVideoState {
  const AirPlayVideoState({
    required this.playing,
    required this.buffering,
    required this.external,
    required this.position,
    required this.duration,
    required this.session,
  });

  final bool playing;
  final bool buffering;

  /// Whether the Apple TV plays it (AVPlayer's external playback).
  final bool external;
  final Duration position;

  /// Zero for a live stream.
  final Duration duration;

  /// The [AirPlayVideoOutput.start] call this state is from.
  final int session;

  factory AirPlayVideoState._fromMap(Map<dynamic, dynamic> map) =>
      AirPlayVideoState(
        playing: map['playing'] as bool? ?? false,
        buffering: map['buffering'] as bool? ?? false,
        external: map['external'] as bool? ?? false,
        position: Duration(milliseconds: map['positionMs'] as int? ?? 0),
        duration: Duration(milliseconds: map['durationMs'] as int? ?? 0),
        session: map['session'] as int? ?? 0,
      );
}

/// One HLS variant of the video on AirPlay.
@immutable
class AirPlayVideoQuality {
  const AirPlayVideoQuality({
    required this.width,
    required this.height,
    required this.bitrate,
  });

  final int width;
  final int height;

  /// Peak bits per second.
  final double bitrate;
}

/// Plays a video on the AirPlay device (an Apple TV), picture and sound,
/// through iOS's AVPlayer (`AirPlayVideoPlayer.swift`).
///
/// A video the app draws itself can't go over AirPlay: only its sound
/// would. While the audio route is AirPlay, the app hands the video's
/// stream to this player, and the Apple TV fetches and plays it. iOS only.
class AirPlayVideoOutput {
  AirPlayVideoOutput._() {
    _channel.setMethodCallHandler((call) async {
      switch (call.method) {
        case 'onState':
          _states.add(AirPlayVideoState._fromMap(call.arguments as Map));
        case 'onCompleted':
          _completions.add((call.arguments as Map)['session'] as int? ?? 0);
        case 'onQualities':
          _qualities.add([
            for (final q in call.arguments as List)
              AirPlayVideoQuality(
                width: (q as Map)['width'] as int? ?? 0,
                height: q['height'] as int? ?? 0,
                bitrate: (q['bitrate'] as num?)?.toDouble() ?? 0,
              ),
          ]);
      }
    });
  }

  static final instance = AirPlayVideoOutput._();

  static const _channel = MethodChannel('flutter_airplay/video');
  final _states = StreamController<AirPlayVideoState>.broadcast();
  final _qualities = StreamController<List<AirPlayVideoQuality>>.broadcast();
  final _completions = StreamController<int>.broadcast();
  int _session = 0;

  /// The number of the last [start]; states and completions carry it.
  int get session => _session;

  /// The session of a video that reached its end, once.
  Stream<int> get completions => _completions.stream;

  /// The player's state, about every second while it plays.
  Stream<AirPlayVideoState> get states => _states.stream;

  /// Plays [url] from [position] (or pauses there without [play]).
  Future<void> start(
    String url, {
    Duration position = Duration.zero,
    bool play = true,
  }) =>
      _channel.invokeMethod('start', {
        'url': url,
        'positionMs': position.inMilliseconds,
        'play': play,
        'session': ++_session,
      });

  /// The stream's variants, once the video has started.
  Stream<List<AirPlayVideoQuality>> get qualities => _qualities.stream;

  /// Caps the stream at [quality]; null lets the player adapt.
  Future<void> setQuality(AirPlayVideoQuality? quality) =>
      _channel.invokeMethod('setQuality', {
        'height': quality?.height ?? 0,
        'bitrate': quality?.bitrate ?? 0,
      });

  Future<void> play() => _channel.invokeMethod('play');

  Future<void> pause() => _channel.invokeMethod('pause');

  Future<void> seek(Duration position) =>
      _channel.invokeMethod('seek', {'positionMs': position.inMilliseconds});

  /// Ends the playback; answers where it was.
  Future<Duration> stop() async {
    final ms = await _channel.invokeMethod<int>('stop') ?? 0;
    return Duration(milliseconds: ms);
  }
}
