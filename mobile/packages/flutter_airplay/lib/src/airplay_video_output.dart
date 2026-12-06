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
    required this.completed,
  });

  final bool playing;
  final bool buffering;

  /// Whether the Apple TV plays it (AVPlayer's external playback).
  final bool external;
  final Duration position;

  /// Zero for a live stream.
  final Duration duration;
  final bool completed;

  factory AirPlayVideoState._fromMap(Map<dynamic, dynamic> map) =>
      AirPlayVideoState(
        playing: map['playing'] as bool? ?? false,
        buffering: map['buffering'] as bool? ?? false,
        external: map['external'] as bool? ?? false,
        position: Duration(milliseconds: map['positionMs'] as int? ?? 0),
        duration: Duration(milliseconds: map['durationMs'] as int? ?? 0),
        completed: map['completed'] as bool? ?? false,
      );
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
      if (call.method == 'onState') {
        _states.add(AirPlayVideoState._fromMap(call.arguments as Map));
      }
    });
  }

  static final instance = AirPlayVideoOutput._();

  static const _channel = MethodChannel('flutter_airplay/video');
  final _states = StreamController<AirPlayVideoState>.broadcast();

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
