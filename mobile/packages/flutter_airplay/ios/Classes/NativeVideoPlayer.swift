import AVFoundation
import Flutter
import UIKit

/// The iPhone's video player: one AVPlayer for the app's TV channels and
/// video playlist items, set up as the Apple TV app sets up its own
/// (`AudioPlayer.swift` there), drawn by `NativeVideoView`s.
///
/// AVPlayer starts HLS at once, decodes in hardware, adapts its variant to
/// the network, and goes to an AirPlay device (an Apple TV) by itself when
/// the listener picks one: external playback is allowed, and the phone
/// then shows where it plays.
///
/// The player is made once and kept: every `start` replaces its item, so
/// the views stay bound and a switch shows the next video in place.
///
/// Channel `flutter_airplay/video`. Calls: `start` {url, positionMs, play,
/// live, session}, `play`, `pause`, `seek` {positionMs}, `setVolume`
/// {volume}, `setQuality` {height, bitrate}, `stop` (answers the position
/// in ms). Events to Dart, each with the `session` of its `start`:
/// `onState` (playing, buffering, external: an AirPlay device plays it,
/// positionMs, durationMs: 0 for live), `onFirstFrame` once the picture
/// shows, `onError` {message}, `onCompleted` at the end, and
/// `onQualities` (the HLS variants).
final class NativeVideoPlayer: NSObject {
    static private(set) var shared: NativeVideoPlayer?

    /// What a live item keeps buffered ahead, as the Apple TV app does: an
    /// outage this long is not seen. On-demand items let AVPlayer choose.
    private static let liveForwardBuffer: TimeInterval = 30

    /// How often the position is sent while a video plays.
    private static let positionInterval = CMTime(value: 1, timescale: 2)

    private let channel: FlutterMethodChannel
    private lazy var player: AVPlayer = makePlayer()
    private var playerObservations: [NSKeyValueObservation] = []
    private var timeObserver: Any?
    private var itemObservations: [NSKeyValueObservation] = []
    private var itemNotifications: [NSObjectProtocol] = []
    private var views = NSHashTable<NativeVideoLayerView>.weakObjects()

    /// Dart's number for the current `start`: events from an earlier one,
    /// still queued, are told apart by it.
    private var session = 0
    private var firstFrameSent = false

    static func register(messenger: FlutterBinaryMessenger) {
        shared = NativeVideoPlayer(messenger: messenger)
    }

    private init(messenger: FlutterBinaryMessenger) {
        channel = FlutterMethodChannel(
            name: "flutter_airplay/video", binaryMessenger: messenger)
        super.init()
        channel.setMethodCallHandler { [weak self] call, result in
            self?.handle(call, result: result)
        }
    }

    private func makePlayer() -> AVPlayer {
        let player = AVPlayer()
        player.allowsExternalPlayback = true
        // Also while the phone mirrors its screen to the Apple TV.
        player.usesExternalPlaybackWhileExternalScreenIsActive = true
        // The Apple TV app's choice: with AVPlayer's own wait, live HLS
        // starts in about half a second and never stalls silently.
        player.automaticallyWaitsToMinimizeStalling = true
        observe(player)
        return player
    }

    // MARK: - Views

    /// Binds a new view to the player: every view shows the same picture
    /// (the inline one and full screen).
    func attach(_ view: NativeVideoLayerView) {
        views.add(view)
        view.playerLayer.player = player
        view.onReadyForDisplay = { [weak self] in self?.checkFirstFrame() }
    }

    // MARK: - Calls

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
                  live: args["live"] as? Bool ?? false,
                  session: args["session"] as? Int ?? 0)
            result(nil)
        case "play":
            player.play()
            result(nil)
        case "pause":
            player.pause()
            result(nil)
        case "seek":
            seek(toMs: args["positionMs"] as? Int ?? 0)
            result(nil)
        case "setVolume":
            player.volume = Float(args["volume"] as? Double ?? 1)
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

    private func start(url: URL, positionMs: Int, play: Bool, live: Bool, session: Int) {
        forgetItem()
        self.session = session
        firstFrameSent = false
        let item = AVPlayerItem(url: url)
        item.preferredForwardBufferDuration = live ? Self.liveForwardBuffer : 0
        observe(item)
        player.replaceCurrentItem(with: item)
        if positionMs > 0 { seek(toMs: positionMs) }
        if play { player.play() } else { player.pause() }
        sendState()
    }

    /// Ends the playback and answers where it was, in ms. The player and
    /// its views stay, for the next `start`.
    private func stop() -> Int {
        let position = Self.milliseconds(player.currentTime())
        player.pause()
        forgetItem()
        player.replaceCurrentItem(with: nil)
        return position
    }

    private func seek(toMs ms: Int) {
        player.seek(to: CMTime(value: CMTimeValue(ms), timescale: 1000))
    }

    /// Caps the stream at [height] and [bitrate]; 0 lets AVPlayer adapt.
    private func setQuality(height: Int, bitrate: Double) {
        guard let item = player.currentItem else { return }
        item.preferredPeakBitRate = bitrate
        if #available(iOS 15.0, *) {
            item.preferredMaximumResolution = height > 0
                ? CGSize(width: CGFloat(height) * 16 / 9 + 1, height: CGFloat(height))
                : .zero
        }
    }

    // MARK: - Observing

    /// For the life of the player: its state, whatever item it has.
    private func observe(_ player: AVPlayer) {
        playerObservations = [
            player.observe(\.timeControlStatus) { [weak self] _, _ in
                DispatchQueue.main.async { self?.playerChanged() }
            },
            player.observe(\.isExternalPlaybackActive) { [weak self] _, _ in
                DispatchQueue.main.async { self?.playerChanged() }
            },
        ]
        timeObserver = player.addPeriodicTimeObserver(
            forInterval: Self.positionInterval, queue: .main
        ) { [weak self] _ in
            guard let self = self, self.player.currentItem != nil else { return }
            self.sendState()
        }
    }

    private func observe(_ item: AVPlayerItem) {
        itemObservations = [
            item.observe(\.status) { [weak self] item, _ in
                DispatchQueue.main.async { self?.statusChanged(of: item) }
            },
        ]
        let center = NotificationCenter.default
        itemNotifications = [
            center.addObserver(
                forName: .AVPlayerItemDidPlayToEndTime, object: item, queue: .main
            ) { [weak self] _ in
                guard let self = self else { return }
                self.channel.invokeMethod("onCompleted", arguments: ["session": self.session])
            },
            center.addObserver(
                forName: .AVPlayerItemFailedToPlayToEndTime, object: item, queue: .main
            ) { [weak self] note in
                let error = note.userInfo?[AVPlayerItemFailedToPlayToEndTimeErrorKey] as? Error
                self?.sendError(error)
            },
        ]
    }

    private func forgetItem() {
        itemObservations.forEach { $0.invalidate() }
        itemObservations = []
        itemNotifications.forEach { NotificationCenter.default.removeObserver($0) }
        itemNotifications = []
    }

    private func statusChanged(of item: AVPlayerItem) {
        guard item === player.currentItem else { return }
        switch item.status {
        case .readyToPlay:
            sendQualities(of: item)
            checkFirstFrame()
        case .failed:
            sendError(item.error)
        default:
            break
        }
    }

    private func playerChanged() {
        checkFirstFrame()
        sendState()
    }

    /// Tells Dart once per `start` that the picture shows: a view drew the
    /// item's first frame, or an AirPlay device plays it.
    private func checkFirstFrame() {
        guard !firstFrameSent,
              let item = player.currentItem,
              item.status == .readyToPlay else { return }
        let shown = player.isExternalPlaybackActive
            || views.allObjects.contains { $0.playerLayer.isReadyForDisplay }
            // No view (the full player closed): the video track plays.
            || (views.allObjects.isEmpty
                && item.presentationSize != .zero
                && player.timeControlStatus == .playing)
        guard shown else { return }
        firstFrameSent = true
        channel.invokeMethod("onFirstFrame", arguments: [
            "session": session,
            "width": Int(item.presentationSize.width),
            "height": Int(item.presentationSize.height),
        ])
    }

    // MARK: - Events

    private func sendState() {
        let item = player.currentItem
        let duration = item?.duration ?? .indefinite
        channel.invokeMethod("onState", arguments: [
            "playing": player.timeControlStatus != .paused,
            "buffering": player.timeControlStatus == .waitingToPlayAtSpecifiedRate,
            "external": player.isExternalPlaybackActive,
            "positionMs": Self.milliseconds(player.currentTime()),
            "durationMs": duration.isIndefinite ? 0 : Self.milliseconds(duration),
            "session": session,
        ] as [String: Any])
    }

    private func sendError(_ error: Error?) {
        channel.invokeMethod("onError", arguments: [
            "session": session,
            "message": error?.localizedDescription ?? "The video could not play",
        ] as [String: Any])
    }

    /// Tells Dart the HLS variants' sizes and peak bit rates, for the
    /// quality picker ("qualities": [{width, height, bitrate}]).
    private func sendQualities(of item: AVPlayerItem) {
        guard #available(iOS 15.0, *),
              let asset = item.asset as? AVURLAsset else { return }
        let session = self.session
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
                guard let self = self, self.session == session else { return }
                self.channel.invokeMethod("onQualities", arguments: [
                    "session": session, "qualities": qualities,
                ] as [String: Any])
            }
        }
    }

    private static func milliseconds(_ time: CMTime) -> Int {
        let seconds = time.seconds
        return seconds.isFinite ? Int(seconds * 1000) : 0
    }
}
