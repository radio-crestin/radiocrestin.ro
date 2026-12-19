import AVFoundation
import Foundation

/// Where the fireplace's crackle plays: a looping player
/// (`LoopingSoundOutput`), or a fake in the tests.
@MainActor
protocol FireplaceSoundOutput: AnyObject {
    var volume: Float { get set }
    var isPlaying: Bool { get }
    func play()
    func pause()
}

/// What the crackle depends on, at a moment.
struct FireplaceSoundInputs: Equatable {
    /// The fire shows: lit in the corner, the station not a video.
    var fireBurns = false
    var level: FireplaceSoundLevel = .quiet
    /// The radio is heard now: it plays and its audio moves (not
    /// connecting, paused or stalled while it buffers).
    var radioIsHeard = false
    /// The app is in front: out of it, the radio goes on alone.
    var isAppActive = true
    /// The fire's sound is on this Apple TV (downloaded).
    var hasSound = false

    /// The crackle's volume now; 0 keeps it silent and paused.
    var volume: Float {
        guard fireBurns, isAppActive, radioIsHeard, hasSound else { return 0 }
        // Not scaled by the station's loudness gain: the gain brings a
        // loud stream down to the level the crackle is a share of.
        return level.share
    }
}

/// The fireplace's crackle under the radio: it plays only while the radio
/// is heard, fading in and out with it in half a second (a pause, a stall
/// while the stream buffers, a station that connects), and stops at once
/// when the app leaves the screen. It never touches the radio: both play
/// in the app's one `.playback` session, which mixes its own players
/// without ducking either.
@MainActor
final class FireplaceMixer {
    /// Half a second, in steps short enough not to be heard.
    nonisolated static let fadeDuration: TimeInterval = 0.5
    private static let fadeStep: TimeInterval = 0.05

    private(set) var inputs = FireplaceSoundInputs()
    private let output: FireplaceSoundOutput
    private let fadeDuration: TimeInterval
    private var fade: Task<Void, Never>?

    /// - Parameter fadeDuration: 0 applies every change at once (tests).
    init(output: FireplaceSoundOutput, fadeDuration: TimeInterval = FireplaceMixer.fadeDuration) {
        self.output = output
        self.fadeDuration = fadeDuration
    }

    /// The volume the crackle is going to.
    var target: Float { inputs.volume }

    func update(_ change: (inout FireplaceSoundInputs) -> Void) {
        var next = inputs
        change(&next)
        guard next != inputs else { return }
        let leftApp = inputs.isAppActive && !next.isAppActive
        inputs = next
        leftApp ? stopAtOnce() : moveToTarget()
    }

    private func stopAtOnce() {
        fade?.cancel()
        fade = nil
        output.volume = 0
        output.pause()
    }

    private func moveToTarget() {
        fade?.cancel()
        let target = target
        if target > 0, !output.isPlaying {
            // From silence: the fade starts from nothing.
            if output.volume > 0 { output.volume = 0 }
            output.play()
        }
        guard fadeDuration > 0 else {
            finish(at: target)
            return
        }
        let start = output.volume
        let steps = max(1, Int((fadeDuration / Self.fadeStep).rounded()))
        fade = Task { [weak self] in
            for step in 1...steps {
                try? await Task.sleep(for: .seconds(Self.fadeStep))
                guard !Task.isCancelled, let self else { return }
                self.output.volume = Self.volume(from: start, to: target,
                                                 progress: Double(step) / Double(steps))
            }
            guard !Task.isCancelled else { return }
            self?.finish(at: target)
        }
    }

    private func finish(at target: Float) {
        output.volume = target
        if target == 0, output.isPlaying { output.pause() }
    }

    /// The volume `progress` (0…1) of the way from `start` to `target`,
    /// on an equal-power curve: a linear fade sounded as if it dropped
    /// at its start.
    static func volume(from start: Float, to target: Float, progress: Double) -> Float {
        let clamped = min(max(progress, 0), 1)
        let curve = Float(sin(clamped * .pi / 2))
        return start + (target - start) * curve
    }
}

/// A sound file that loops without a gap, for the crackle.
@MainActor
final class LoopingSoundOutput: FireplaceSoundOutput {
    private let player = AVQueuePlayer()
    private var looper: AVPlayerLooper?
    private var file: URL?

    init() {
        player.volume = 0
        // Not in the system's Now Playing, which is the radio's.
        player.allowsExternalPlayback = false
        player.automaticallyWaitsToMinimizeStalling = false
        #if targetEnvironment(simulator)
        // Silent in the simulator, as the radio is (`AudioPlayer`):
        // RC_SOUND=1 in the scheme's environment brings it back.
        player.isMuted = ProcessInfo.processInfo.environment["RC_SOUND"] != "1"
        #endif
    }

    /// The file to loop; nil empties the player.
    func load(_ file: URL?) {
        guard file != self.file else { return }
        self.file = file
        looper?.disableLooping()
        looper = nil
        player.removeAllItems()
        guard let file else { return }
        looper = AVPlayerLooper(player: player, templateItem: AVPlayerItem(url: file))
    }

    var volume: Float {
        get { player.volume }
        set { player.volume = newValue }
    }

    var isPlaying: Bool { player.rate != 0 }

    func play() {
        guard file != nil else { return }
        player.play()
    }

    func pause() {
        player.pause()
    }
}
