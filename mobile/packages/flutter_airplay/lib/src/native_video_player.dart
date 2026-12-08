import 'dart:async';

import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';

/// What the native video player reports, about twice a second while it
/// plays and at every change.
@immutable
class NativeVideoState {
  const NativeVideoState({
    required this.playing,
    required this.buffering,
    required this.external,
    required this.position,
    required this.duration,
    required this.session,
  });

  final bool playing;
  final bool buffering;

  /// Whether an AirPlay device (an Apple TV) plays it, not the phone.
  final bool external;
  final Duration position;

  /// Zero for a live stream.
  final Duration duration;

  /// The [NativeVideoPlayer.start] call this state is from.
  final int session;

  factory NativeVideoState._fromMap(Map<dynamic, dynamic> map) =>
      NativeVideoState(
        playing: map['playing'] as bool? ?? false,
        buffering: map['buffering'] as bool? ?? false,
        external: map['external'] as bool? ?? false,
        position: Duration(milliseconds: map['positionMs'] as int? ?? 0),
        duration: Duration(milliseconds: map['durationMs'] as int? ?? 0),
        session: map['session'] as int? ?? 0,
      );
}

/// One HLS variant of the video.
@immutable
class NativeVideoQuality {
  const NativeVideoQuality({
    required this.width,
    required this.height,
    required this.bitrate,
  });

  final int width;
  final int height;

  /// Peak bits per second.
  final double bitrate;
}

/// An event of one [NativeVideoPlayer.start]: its [session] and what it
/// carries.
@immutable
class NativeVideoEvent<T> {
  const NativeVideoEvent(this.session, this.value);

  final int session;
  final T value;
}

/// The iPhone's video player: iOS's AVPlayer, as the Apple TV app plays
/// video (`NativeVideoPlayer.swift`), drawn by [NativeVideoView]s.
///
/// It starts HLS at once, decodes in hardware and adapts to the network.
/// When the listener picks an AirPlay device it plays there by itself,
/// picture and sound ([NativeVideoState.external]). iOS only.
class NativeVideoPlayer {
  NativeVideoPlayer._() {
    _channel.setMethodCallHandler(_onCall);
  }

  static final instance = NativeVideoPlayer._();

  static const _channel = MethodChannel('flutter_airplay/video');
  final _states = StreamController<NativeVideoState>.broadcast();
  final _firstFrames = StreamController<NativeVideoEvent<Size>>.broadcast();
  final _errors = StreamController<NativeVideoEvent<String>>.broadcast();
  final _completions = StreamController<int>.broadcast();
  final _qualities =
      StreamController<NativeVideoEvent<List<NativeVideoQuality>>>.broadcast();
  int _session = 0;

  Future<void> _onCall(MethodCall call) async {
    final args = call.arguments as Map? ?? const {};
    final session = args['session'] as int? ?? 0;
    switch (call.method) {
      case 'onState':
        _states.add(NativeVideoState._fromMap(args));
      case 'onFirstFrame':
        _firstFrames.add(NativeVideoEvent(
            session,
            Size((args['width'] as int? ?? 0).toDouble(),
                (args['height'] as int? ?? 0).toDouble())));
      case 'onError':
        _errors.add(NativeVideoEvent(session, args['message'] as String? ?? ''));
      case 'onCompleted':
        _completions.add(session);
      case 'onQualities':
        _qualities.add(NativeVideoEvent(session, [
          for (final q in args['qualities'] as List? ?? const [])
            NativeVideoQuality(
              width: (q as Map)['width'] as int? ?? 0,
              height: q['height'] as int? ?? 0,
              bitrate: (q['bitrate'] as num?)?.toDouble() ?? 0,
            ),
        ]));
    }
  }

  /// The number of the last [start]; every event carries the one it is
  /// from.
  int get session => _session;

  /// The player's state.
  Stream<NativeVideoState> get states => _states.stream;

  /// Once per [start]: the picture shows (a view drew its first frame, or
  /// an AirPlay device plays it), with the video's size.
  Stream<NativeVideoEvent<Size>> get firstFrames => _firstFrames.stream;

  /// Why the video stopped or could not start.
  Stream<NativeVideoEvent<String>> get errors => _errors.stream;

  /// The session of a video that reached its end.
  Stream<int> get completions => _completions.stream;

  /// The stream's variants, once it is ready.
  Stream<NativeVideoEvent<List<NativeVideoQuality>>> get qualities =>
      _qualities.stream;

  /// Plays [url] from [position] (or pauses there without [play]); a
  /// [live] stream keeps 30 s buffered, as the Apple TV app does.
  /// Answers the new session.
  Future<int> start(
    String url, {
    Duration position = Duration.zero,
    bool play = true,
    bool live = false,
  }) async {
    final session = ++_session;
    await _channel.invokeMethod('start', {
      'url': url,
      'positionMs': position.inMilliseconds,
      'play': play,
      'live': live,
      'session': session,
    });
    return session;
  }

  Future<void> play() => _channel.invokeMethod('play');

  Future<void> pause() => _channel.invokeMethod('pause');

  Future<void> seek(Duration position) =>
      _channel.invokeMethod('seek', {'positionMs': position.inMilliseconds});

  /// In the 0..1 range.
  Future<void> setVolume(double volume) =>
      _channel.invokeMethod('setVolume', {'volume': volume});

  /// Caps the stream at [quality]; null lets the player adapt.
  Future<void> setQuality(NativeVideoQuality? quality) =>
      _channel.invokeMethod('setQuality', {
        'height': quality?.height ?? 0,
        'bitrate': quality?.bitrate ?? 0,
      });

  /// Ends the playback; answers where it was. The player stays for the
  /// next [start].
  Future<Duration> stop() async {
    final ms = await _channel.invokeMethod<int>('stop') ?? 0;
    return Duration(milliseconds: ms);
  }
}

/// The picture of the [NativeVideoPlayer]: an `AVPlayerLayer` iOS draws
/// itself, letter- or pillar-boxed on black. Several can show it at once
/// (inline and full screen). iOS only.
class NativeVideoView extends StatelessWidget {
  const NativeVideoView({super.key});

  @override
  Widget build(BuildContext context) => const UiKitView(
        viewType: 'flutter_airplay/video_view',
        // Taps go to the Flutter controls over the picture.
        hitTestBehavior: PlatformViewHitTestBehavior.transparent,
      );
}
