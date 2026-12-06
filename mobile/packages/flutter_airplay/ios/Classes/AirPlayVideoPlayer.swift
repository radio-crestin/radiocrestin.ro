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
/// Channel `flutter_airplay/video`. Calls: `start` {url, positionMs, play},
/// `play`, `pause`, `seek` {positionMs}, `stop` (answers the position in ms).
/// Events to Dart (`onState`): playing, buffering, external (the TV shows
/// it), positionMs, durationMs (0 for live), completed.
final class AirPlayVideoPlayer: NSObject {
    private let channel: FlutterMethodChannel
    private var player: AVPlayer?
    private var timeObserver: Any?
    private var observations: [NSKeyValueObservation] = []
    private var endObserver: NSObjectProtocol?
    private var completed = false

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
                  play: args["play"] as? Bool ?? true)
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
        case "stop":
            result(stop())
        default:
            result(FlutterMethodNotImplemented)
        }
    }

    private func start(url: URL, positionMs: Int, play: Bool) {
        _ = stop()
        completed = false
        let player = AVPlayer(playerItem: AVPlayerItem(url: url))
        player.allowsExternalPlayback = true
        // Also while the phone mirrors its screen to the Apple TV.
        player.usesExternalPlaybackWhileExternalScreenIsActive = true
        self.player = player
        observe(player)
        if positionMs > 0 { seek(toMs: positionMs) }
        if play { player.play() }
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
            self?.completed = true
            self?.sendState()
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
            "completed": completed,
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
