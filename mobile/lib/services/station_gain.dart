import 'dart:math' as math;

import 'hls_start_variant.dart';

/// The station's loudness gain (`audio_gain_db`), where the app must apply
/// it itself.
///
/// Every station broadcasts at its own loudness, so the backend gives each
/// one a fixed gain that brings it to about -16 LUFS. Its HLS pipeline
/// applies the gain to the radio HLS it publishes on the origin's hosts
/// ([HlsStartVariant.hosts]), so that stream already carries it and must
/// not get it twice. Everything else a live radio station plays, its
/// direct MP3/AAC stream above all, arrives as the station broadcasts it:
/// there the app applies the gain.
///
/// An attenuation is the player's volume. A boost needs a gain stage after
/// the decoder: Android's `LoudnessEnhancer`, which has its own limiter;
/// the other platforms have none, and play a boost at 0 dB.
///
/// Playlist items, TV and video are not live radio: the gain is measured on
/// a station's live audio, and they play as they are.
class StationGain {
  const StationGain._();

  /// The gain in dB the app applies to the stream of [streamType] at
  /// [streamUrl] of a station whose gain is [stationGainDb]: the station's
  /// gain, or 0 for a stream that carries it already ([carriesGain]) and
  /// for a station without one.
  static double decibelsToApply({
    required double? stationGainDb,
    required String? streamType,
    required String streamUrl,
  }) {
    final gain = stationGainDb;
    if (gain == null || !gain.isFinite) return 0;
    if (carriesGain(streamType: streamType, streamUrl: streamUrl)) return 0;
    return gain;
  }

  /// Whether the stream already carries the station's gain: the radio HLS
  /// the backend publishes on one of the origin's hosts. Another host's HLS
  /// does not go through the backend's pipeline.
  static bool carriesGain({
    required String? streamType,
    required String streamUrl,
  }) {
    if (streamType != 'HLS') return false;
    final host = Uri.tryParse(streamUrl)?.host.toLowerCase();
    return host != null && HlsStartVariant.hosts.contains(host);
  }

  /// The amplitude factor of [decibels]: 10^(dB/20), so -6 dB halves it.
  static double linear(double decibels) =>
      math.pow(10, decibels / 20).toDouble();

  /// The volume factor that applies [decibels]: their factor for an
  /// attenuation, 1 for 0 dB or a boost, which a volume cannot raise.
  static double attenuation(double decibels) =>
      decibels.isFinite && decibels < 0 ? linear(decibels) : 1;

  /// The boost in dB a gain stage applies for [decibels]: 0 for an
  /// attenuation, which the volume applies.
  static double boost(double decibels) =>
      decibels.isFinite && decibels > 0 ? decibels : 0;
}
