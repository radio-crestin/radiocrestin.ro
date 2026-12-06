import Foundation

/// The station's loudness gain (`audio_gain_db`), where the app must apply
/// it itself.
///
/// Every station broadcasts at its own loudness, so the backend gives each
/// one a fixed gain that brings it to about -16 LUFS. Its HLS pipeline
/// applies the gain to the radio HLS it publishes on the origin's hosts
/// (`backend/streaming`, an ffmpeg `volume` filter), so that stream already
/// carries it and must not get it twice. Everything else a live radio
/// station plays, its direct MP3/AAC stream above all, arrives as the
/// station broadcasts it: there the app applies the gain.
///
/// Only attenuation is possible here, through `AVPlayer.volume` (at most 1).
/// A boost needs a gain stage in the audio path, and the one AVFoundation
/// offers for a non-HLS item, an `MTAudioProcessingTap` in the item's
/// `AVAudioMix`, is never called for most Icecast streams: it ran for 2 of
/// the 7 direct streams tested, and for none of the 4 stations with a
/// positive gain (macOS 27's AVFoundation, 2026-12-07). A positive gain
/// therefore plays at 0 dB, as the station broadcasts.
///
/// Playlist items and video are not live radio: the gain is measured on a
/// station's live audio, and they play as they are.
enum StationGain {
    /// The gain in dB the app applies to `stream` of a station of `kind`
    /// whose gain is `stationGainDb`: the station's gain, or 0 for a stream
    /// that already carries it (`carriesGain`), for a station other than
    /// live radio, and for a station without one.
    static func decibelsToApply(
        stationGainDb: Double?,
        kind: StationKind,
        stream: StationStream,
        originHosts: Set<String>
    ) -> Double {
        guard kind == .radio,
              let gain = stationGainDb, gain.isFinite,
              !carriesGain(stream, originHosts: originHosts)
        else { return 0 }
        return gain
    }

    /// Whether `stream` already carries the station's gain: the radio HLS
    /// the backend publishes on one of `originHosts` (lowercase). Another
    /// host's HLS does not go through the backend's pipeline.
    static func carriesGain(
        _ stream: StationStream, originHosts: Set<String>
    ) -> Bool {
        guard stream.isHls,
              let host = URL(string: stream.streamUrl)?.host?.lowercased()
        else { return false }
        return originHosts.contains(host)
    }

    /// The amplitude factor of `decibels`: 10^(dB/20), so -6 dB halves it.
    static func linear(decibels: Double) -> Double {
        pow(10, decibels / 20)
    }

    /// The `AVPlayer.volume` that applies `decibels`: their factor for an
    /// attenuation, 1 for 0 dB or a boost, which it cannot raise above.
    static func playerVolume(decibels: Double) -> Float {
        guard decibels.isFinite, decibels < 0 else { return 1 }
        return Float(linear(decibels: decibels))
    }
}
