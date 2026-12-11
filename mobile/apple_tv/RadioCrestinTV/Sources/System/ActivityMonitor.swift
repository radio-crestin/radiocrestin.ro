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
    /// Play/Pause plays or pauses without ending it.
    var swallowsNextInput = false

    /// Set while a resting screen shows whose Back is the system's, which
    /// leaves the app, instead of waking the screen.
    var backLeavesRest = false

    /// Until then a press or swipe only finishes the waking: right after
    /// the screen comes back, a second touch of the same gesture, or a
    /// click following a swipe, must not act on the button under it.
    var swallowsUntil = Date.distantPast

    /// The press or swipe that woke the screen is still down. The screen
    /// gives its focus back once it is up: moved while the press was down,
    /// the focus took the press, and the button it landed on acted on it.
    @Published private(set) var isWakingInputDown = false

    private static let publishInterval: TimeInterval = 0.25

    /// The focus moved: the listener is browsing, whatever the remote
    /// sent. A swipe that keeps its finger on the touch surface reaches the
    /// window's recognizer once, at its start, and the screensaver came up
    /// while the listener moved across the buttons. Not while the screen
    /// rests: its focus catcher taking the focus is no use of the remote.
    func focusMoved() {
        guard !swallowsNextInput else { return }
        noteActivity()
    }

    private var focusObserver: NSObjectProtocol?

    /// Every focus move anywhere in the app counts as activity.
    func followFocus() {
        guard focusObserver == nil else { return }
        focusObserver = NotificationCenter.default.addObserver(
            forName: UIFocusSystem.didUpdateNotification, object: nil, queue: .main
        ) { _ in
            MainActor.assumeIsolated { ActivityMonitor.shared.focusMoved() }
        }
    }

    /// The remote was used.
    func noteActivity(at date: Date = Date()) {
        guard date.timeIntervalSince(lastActivity) >= Self.publishInterval
        else { return }
        lastActivity = date
    }

    /// The input that last woke the screen was a click (the touch surface
    /// or the select button pressed), not a swipe or another button: over a
    /// paused station it plays it again (`AudioPlayer.restWoken`).
    private(set) var wokeByClick = false

    /// The next wake takes the resting screen away in one frame, without
    /// its fade (`wakeAtOnce`).
    private(set) var wakesAtOnce = false

    /// The remote was used to end the idle mode: published at once.
    func wake(at date: Date = Date()) {
        swallowsNextInput = false
        wokeByClick = false
        wakesAtOnce = false
        lastActivity = date
    }

    /// A wake that shows the screen under the resting one in the next
    /// frame: a channel change shows the new station's page at once (the
    /// user: "changing the stations shouldn't have an animation but render
    /// it directly and very fast").
    func wakeAtOnce() {
        wake()
        wakesAtOnce = true
    }

    /// The waking press or swipe went down (`RemoteActivityRecognizer`).
    func wakingInputBegan(byClick: Bool = false) {
        isWakingInputDown = true
        wake()
        wokeByClick = byClick
    }

    func wakingInputEnded() {
        if isWakingInputDown { isWakingInputDown = false }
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
        // The remote's touch surface sends indirect touches: said outright,
        // so a swipe wakes the resting screen as a click does.
        allowedTouchTypes = [
            NSNumber(value: UITouch.TouchType.indirect.rawValue),
            NSNumber(value: UITouch.TouchType.direct.rawValue)
        ]
        // Every press type (the default): it must take part in every
        // input, as the others wait for it while the screen rests.
    }

    override func pressesBegan(_ presses: Set<UIPress>, with event: UIPressesEvent) {
        // Play/Pause and a TV remote's channel buttons act on what plays,
        // the screen resting on: they are not taken to wake it.
        let actsOnPlayback = presses.contains {
            [.playPause, .pageUp, .pageDown].contains($0.type)
        }
        let isBack = presses.contains { $0.type == .menu }
        let isClick = presses.contains { $0.type == .select }
        handleInput(swallowable: !actsOnPlayback, isBack: isBack, isClick: isClick)
    }

    override func touchesBegan(_ touches: Set<UITouch>, with event: UIEvent) {
        handleInput(swallowable: true)
    }

    /// A swipe whose start went to the focus engine still wakes the
    /// screen as it moves.
    override func touchesMoved(_ touches: Set<UITouch>, with event: UIEvent) {
        guard state == .possible else { return }
        handleInput(swallowable: true)
    }

    override func pressesEnded(_ presses: Set<UIPress>, with event: UIPressesEvent) {
        end(as: .ended)
    }

    override func touchesEnded(_ touches: Set<UITouch>, with event: UIEvent) {
        end(as: .ended)
    }

    override func pressesCancelled(_ presses: Set<UIPress>, with event: UIPressesEvent) {
        end(as: .cancelled)
    }

    override func touchesCancelled(_ touches: Set<UITouch>, with event: UIEvent) {
        end(as: .cancelled)
    }

    /// Also once an input it never took ends: nothing stays down for good.
    override func reset() {
        super.reset()
        MainActor.assumeIsolated { ActivityMonitor.shared.wakingInputEnded() }
    }

    private func end(as final: UIGestureRecognizer.State) {
        guard state == .began else { return }
        state = final
        MainActor.assumeIsolated { ActivityMonitor.shared.wakingInputEnded() }
    }

    private func handleInput(swallowable: Bool, isBack: Bool = false, isClick: Bool = false) {
        MainActor.assumeIsolated {
            let monitor = ActivityMonitor.shared
            if monitor.swallowsNextInput, isBack, monitor.backLeavesRest {
                // The system's: out of the app, the resting screen still up.
                state = .failed
            } else if monitor.swallowsNextInput || Date() < monitor.swallowsUntil {
                // Taken: the press or swipe only wakes the screen.
                if swallowable {
                    monitor.wakingInputBegan(byClick: isClick)
                    state = .began
                } else {
                    // Play/Pause plays or pauses, the channel buttons step,
                    // and the screen rests on: paused, it shows the station
                    // marked paused.
                    state = .failed
                }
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

    /// Watches every window of the app's scenes, and the focus.
    func installOnAllWindows() {
        followFocus()
        for case let scene as UIWindowScene in UIApplication.shared.connectedScenes {
            scene.windows.forEach(install(on:))
        }
    }
}
