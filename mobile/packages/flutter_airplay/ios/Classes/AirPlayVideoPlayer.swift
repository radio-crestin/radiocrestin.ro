import AVFoundation
import Flutter

/// Plays a video on the AirPlay device the audio goes to (an Apple TV), with
/// its picture and sound, through an AVPlayer.
///
/// The app's own video engine (libmpv) draws into a Flutter texture, which
/// AirPlay can't carry: only its sound would reach the TV. While the audio
/// route is AirPlay, Dart hands the video to this player instead
/// (`AirPlayVideoOutput`): an AVPlayer that allows external playback sends
/// the stream to the Apple TV, which fetches and plays it itself.
///
/// Channel `flutter_airplay/video`. Calls: `start` {url, positionMs, play,
/// session},
/// `play`, `pause`, `seek` {positionMs}, `setQuality` {height, bitrate},
/// `stop` (answers the position in ms). Events to Dart: `onState` (playing,
/// buffering, external: the TV shows it, positionMs, durationMs: 0 for live,
/// session), `onCompleted` {session} once at the end, and `onQualities`
/// (the HLS variants).
final class AirPlayVideoPlayer: NSObject {
    private let channel: FlutterMethodChannel
    private var player: AVPlayer?
    private var timeObserver: Any?
    private var observations: [NSKeyValueObservation] = []
    private var endObserver: NSObjectProtocol?
    /// Dart's number for the current `start`: events from an earlier one,
    /// still queued, are told apart by it.
    private var session = 0

    private static var instance: AirPlayVideoPlayer?

    static func register(messenger: FlutterBinaryMessenger) {
        instance = AirPlayVideoPlayer(messenger: messenger)
    }

    private init(messenger: FlutterBinaryMessenger) {
        channel = FlutterMethodChannel(name: "flutter_airplay/video", binaryMessenger: messenger)
        super.init()
        channel.setMethodCallHandler { [weak self] call, result in
            self?.handle(call, result: result)
        }
    }

    private func handle(_ call: FlutterMethodCall, result: @escaping FlutterResult) {
        let args = call.arguments as? [String: Any] ?? [:]
        switch call.method {
        case "start":
            guard let text = args["url"] as? String, let url = URL(string: text) else {
                result(FlutterError(code: "bad_url", message: "No video URL", details: nil))
                return
            }
            start(url: url,
                  positionMs: args["positionMs"] as? Int ?? 0,
                  play: args["play"] as? Bool ?? true,
                  session: args["session"] as? Int ?? 0)
            result(nil)
        case "play":
            player?.play()
            result(nil)
        case "pause":
            player?.pause()
            result(nil)
        case "seek":
            seek(toMs: args["positionMs"] as? Int ?? 0)
            result(nil)
        case "setQuality":
            setQuality(height: args["height"] as? Int ?? 0,
                       bitrate: args["bitrate"] as? Double ?? 0)
            result(nil)
        case "stop":
            result(stop())
        default:
            result(FlutterMethodNotImplemented)
        }
    }

    private func start(url: URL, positionMs: Int, play: Bool, session: Int) {
        _ = stop()
        self.session = session
        let player = AVPlayer(playerItem: AVPlayerItem(url: url))
        player.allowsExternalPlayback = true
        // Also while the phone mirrors its screen to the Apple TV.
        player.usesExternalPlaybackWhileExternalScreenIsActive = true
        self.player = player
        observe(player)
        if positionMs > 0 { seek(toMs: positionMs) }
        if play { player.play() }
        sendQualities(of: player)
    }

    /// Tells Dart the HLS variants' heights and peak bit rates, for the
    /// quality picker ("qualities": [{height, bitrate}]).
    private func sendQualities(of player: AVPlayer) {
        guard #available(iOS 15.0, *),
              let asset = player.currentItem?.asset as? AVURLAsset else { return }
        Task { [weak self] in
            guard let variants = try? await asset.load(.variants) else { return }
            let qualities: [[String: Any]] = variants.compactMap { variant in
                guard let size = variant.videoAttributes?.presentationSize,
                      size.height > 0 else { return nil }
                return ["height": Int(size.height),
                        "width": Int(size.width),
                        "bitrate": variant.peakBitRate ?? 0]
            }
            await MainActor.run {
                guard let self = self, self.player === player else { return }
                self.channel.invokeMethod("onQualities", arguments: qualities)
            }
        }
    }

    /// Caps the stream at [height] and [bitrate]; 0 lets AVPlayer adapt.
    private func setQuality(height: Int, bitrate: Double) {
        guard let item = player?.currentItem else { return }
        item.preferredPeakBitRate = bitrate
        if #available(iOS 15.0, *) {
            item.preferredMaximumResolution = height > 0
                ? CGSize(width: CGFloat(height) * 16 / 9 + 1, height: CGFloat(height))
                : .zero
        }
    }

    private func observe(_ player: AVPlayer) {
        observations = [
            player.observe(\.timeControlStatus) { [weak self] _, _ in self?.sendState() },
            player.observe(\.isExternalPlaybackActive) { [weak self] _, _ in self?.sendState() },
        ]
        timeObserver = player.addPeriodicTimeObserver(
            forInterval: CMTime(seconds: 1, preferredTimescale: 600),
            queue: .main
        ) { [weak self] _ in self?.sendState() }
        endObserver = NotificationCenter.default.addObserver(
            forName: .AVPlayerItemDidPlayToEndTime,
            object: player.currentItem,
            queue: .main
        ) { [weak self] _ in
            guard let self = self else { return }
            self.channel.invokeMethod("onCompleted", arguments: ["session": self.session])
        }
    }

    private func seek(toMs ms: Int) {
        player?.seek(to: CMTime(value: CMTimeValue(ms), timescale: 1000))
    }

    /// Ends the playback and answers where it was, in ms.
    private func stop() -> Int {
        guard let player = player else { return 0 }
        let position = Self.milliseconds(player.currentTime())
        player.pause()
        if let timeObserver = timeObserver { player.removeTimeObserver(timeObserver) }
        if let endObserver = endObserver { NotificationCenter.default.removeObserver(endObserver) }
        observations.forEach { $0.invalidate() }
        observations = []
        timeObserver = nil
        endObserver = nil
        player.replaceCurrentItem(with: nil)
        self.player = nil
        return position
    }

    private func sendState() {
        guard let player = player else { return }
        let duration = player.currentItem?.duration ?? .indefinite
        let state: [String: Any] = [
            "playing": player.timeControlStatus != .paused,
            "buffering": player.timeControlStatus == .waitingToPlayAtSpecifiedRate,
            "external": player.isExternalPlaybackActive,
            "positionMs": Self.milliseconds(player.currentTime()),
            "durationMs": duration.isIndefinite ? 0 : Self.milliseconds(duration),
            "session": session,
        ]
        DispatchQueue.main.async { [weak self] in
            self?.channel.invokeMethod("onState", arguments: state)
        }
    }

    private static func milliseconds(_ time: CMTime) -> Int {
        let seconds = time.seconds
        return seconds.isFinite ? Int(seconds * 1000) : 0
    }
}
