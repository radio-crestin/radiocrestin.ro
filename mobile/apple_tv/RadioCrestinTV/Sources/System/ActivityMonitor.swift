import UIKit

/// When the listener last used the remote, for the player's idle mode and
/// the home screen's screensaver.
///
/// A gesture recognizer on the window (`RemoteActivityRecognizer`) tells
/// it of every press and swipe: SwiftUI has no hook that sees them all,
/// whichever view holds the focus.
@MainActor
final class ActivityMonitor: ObservableObject {
    static let shared = ActivityMonitor()

    /// The last press or swipe. Published at most every quarter second: a
    /// swipe sends many touches.
    @Published private(set) var lastActivity = Date()

    /// Set while the idle mode or the screensaver shows: the press or swipe
    /// that ends it does nothing else, as with the system's screensaver.
    /// Play/Pause still plays or pauses.
    var swallowsNextInput = false

    private static let publishInterval: TimeInterval = 0.25

    /// The remote was used.
    func noteActivity(at date: Date = Date()) {
        guard date.timeIntervalSince(lastActivity) >= Self.publishInterval
        else { return }
        lastActivity = date
    }

    /// The remote was used to end the idle mode: published at once.
    func wake(at date: Date = Date()) {
        swallowsNextInput = false
        lastActivity = date
    }
}

/// Watches the window for presses and swipes and tells `ActivityMonitor`.
///
/// It never gets in the way: it fails as soon as an input begins, so the
/// focused view handles it as usual, except for the input that ends the
/// idle mode, which it takes for itself (recognized: the views get it
/// cancelled), so that press does nothing else. Play/Pause still plays or
/// pauses. Installed on every window by `ActivityMonitor.install(on:)`.
final class RemoteActivityRecognizer: UIGestureRecognizer {
    override init(target: Any?, action: Selector?) {
        super.init(target: target, action: action)
        cancelsTouchesInView = true
        delaysTouchesBegan = false
        // Every press type (the default): it must take part in every
        // input, as the others wait for it while the screen rests.
    }

    override func pressesBegan(_ presses: Set<UIPress>, with event: UIPressesEvent) {
        let isPlayPause = presses.contains { $0.type == .playPause }
        handleInput(swallowable: !isPlayPause)
    }

    override func touchesBegan(_ touches: Set<UITouch>, with event: UIEvent) {
        handleInput(swallowable: true)
    }

    override func pressesEnded(_ presses: Set<UIPress>, with event: UIPressesEvent) {
        if state == .began { state = .ended }
    }

    override func touchesEnded(_ touches: Set<UITouch>, with event: UIEvent) {
        if state == .began { state = .ended }
    }

    override func pressesCancelled(_ presses: Set<UIPress>, with event: UIPressesEvent) {
        if state == .began { state = .cancelled }
    }

    override func touchesCancelled(_ touches: Set<UITouch>, with event: UIEvent) {
        if state == .began { state = .cancelled }
    }

    private func handleInput(swallowable: Bool) {
        MainActor.assumeIsolated {
            let monitor = ActivityMonitor.shared
            if monitor.swallowsNextInput {
                monitor.wake()
                // Taken: the press or swipe only wakes the screen.
                state = swallowable ? .began : .failed
            } else {
                monitor.noteActivity()
                state = .failed
            }
        }
    }
}

extension RemoteActivityRecognizer: UIGestureRecognizerDelegate {
    /// Alongside the views' own recognizers, except while it takes the
    /// press that wakes the screen: the focused button's tap would then
    /// act on it too (a press on play/pause paused the radio).
    func gestureRecognizer(
        _ gestureRecognizer: UIGestureRecognizer,
        shouldRecognizeSimultaneouslyWith other: UIGestureRecognizer
    ) -> Bool { state != .began }

    /// While the screen rests, every other recognizer waits for this one,
    /// the system's own too: a swipe on the remote's touch surface (or
    /// the iPhone's remote) moved the focus behind the screensaver before
    /// this one took it. Otherwise this one fails at once, so they wait
    /// for nothing.
    func gestureRecognizer(
        _ gestureRecognizer: UIGestureRecognizer,
        shouldBeRequiredToFailBy other: UIGestureRecognizer
    ) -> Bool {
        MainActor.assumeIsolated { ActivityMonitor.shared.swallowsNextInput }
    }
}

extension ActivityMonitor {
    /// Watches `window` for the remote's use; once per window.
    func install(on window: UIWindow) {
        guard !(window.gestureRecognizers ?? []).contains(where: {
            $0 is RemoteActivityRecognizer
        }) else { return }
        let recognizer = RemoteActivityRecognizer(target: nil, action: nil)
        recognizer.delegate = recognizer
        window.addGestureRecognizer(recognizer)
    }

    /// Watches every window of the app's scenes.
    func installOnAllWindows() {
        for case let scene as UIWindowScene in UIApplication.shared.connectedScenes {
            scene.windows.forEach(install(on:))
        }
    }
}
