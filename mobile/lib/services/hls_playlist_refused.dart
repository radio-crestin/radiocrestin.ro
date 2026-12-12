import 'dart:async';

/// An HLS stream's playlist that its server refused (`4xx`), as the app's
/// own GET of it found while the player loaded it. The load then fails at
/// once and the station moves on to its next stream.
///
/// The player alone is slow to give up on a refusal: ExoPlayer retries a
/// playlist's 404 three times, 0, 1 and 2 s apart, and the app then loads
/// `index.m3u8` in place of a start variant it takes as missing, which
/// fails the same way. During the servers' maintenance the origin refuses
/// every playlist with Cloudflare's 404, and a station took 6-7 s to reach
/// a stream that plays.
class HlsPlaylistRefused implements Exception {
  const HlsPlaylistRefused(this.status);

  /// The playlist's HTTP status.
  final int status;

  /// Whether [status] refuses the playlist: any `4xx`. A `5xx`, or no
  /// answer at all, may pass; the player's own retries and load timeout
  /// decide then, as before.
  static bool refuses(int status) => status >= 400 && status < 500;

  /// Fails with [HlsPlaylistRefused] once [playlistStatus] refuses the
  /// playlist, and never completes otherwise: a load raced against it
  /// decides by itself.
  static Future<Never> watch(Future<int?> playlistStatus) async {
    final status = await playlistStatus;
    if (status != null && refuses(status)) throw HlsPlaylistRefused(status);
    return Completer<Never>().future;
  }

  @override
  String toString() => 'HlsPlaylistRefused: HTTP $status';
}
