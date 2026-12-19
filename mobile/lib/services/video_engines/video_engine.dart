import 'package:media_kit/media_kit.dart' show SubtitleTrack, VideoTrack;

/// What a [VideoEngine] reports about the media it plays, to
/// `VideoPlaybackService`, which keeps it for the app.
abstract interface class VideoEngineEvents {
  void onPosition(Duration position);

  /// Zero for a live stream.
  void onDuration(Duration duration);
  void onBuffering(bool buffering);
  void onPlaying(bool playing);

  /// The media reached its end.
  void onCompleted();
  void onError(String message);

  /// The current media's first frame is on the screen, or on the AirPlay
  /// device that plays it.
  void onFirstFrame();

  /// The qualities the current media offers (HLS variants).
  void onVideoTracks(List<VideoTrack> tracks);
  void onSelectedVideoTrack(VideoTrack track);

  /// The subtitle tracks the player found in the current media, and the
  /// one it shows.
  void onSubtitleTracks(List<SubtitleTrack> tracks);
  void onSelectedSubtitle(SubtitleTrack track);

  /// The WebVTT renditions of the current media's HLS master, which the
  /// player itself leaves out; [VideoEngine.setSubtitleTrack] loads one.
  void onSubtitleRenditions(List<SubtitleTrack> renditions);

  /// The subtitle text on screen now.
  void onSubtitleText(List<String> texts);

  /// Whether an AirPlay device (an Apple TV) plays the video now.
  void onExternal(bool external);
}

/// A player the app's video mode plays through: libmpv
/// (`MpvVideoEngine`: Android, Android TV, desktop) or iOS's AVPlayer
/// (`NativeVideoEngine`). One per app, kept for every video.
abstract class VideoEngine {
  /// Makes the player, once; [open] does it too. Cheap to call again.
  Future<void> prepare();

  /// Plays [url] (or pauses on it without [play]), from [startPosition]
  /// for on-demand media. A [live] stream has no timeline.
  Future<void> open(
    String url, {
    required bool live,
    required bool play,
    Duration? startPosition,
  });

  Future<void> play();
  Future<void> pause();
  Future<void> seek(Duration position);

  /// Stops and forgets the media; the player stays for the next [open].
  Future<void> stop();

  /// In the 0..1 range.
  Future<void> setVolume(double volume);

  /// One of the tracks [VideoEngineEvents.onVideoTracks] offered, or
  /// [VideoTrack.auto].
  Future<void> setVideoTrack(VideoTrack track);

  /// Shows [track] (one the events offered, or one read from its
  /// playlist), or none with [SubtitleTrack.no].
  Future<void> setSubtitleTrack(SubtitleTrack track);

  Future<void> dispose();
}
