import SwiftUI
import UIKit

/// The Siri Remote's touch surface and its left and right buttons, for a
/// clip's progress bar in focus (`VodScrubber`) or the video with its
/// controls hidden, as in Apple's player: the thumb sliding (or circling)
/// on the surface moves the head with it, and lifting it seeks there; a
/// click on the left or right edge jumps 10 s, held it runs on.
///
/// SwiftUI's move command cannot tell a click from a swipe (both move
/// it), and a focusable SwiftUI view is no UIView, so the window's
/// recognizers listen while the bar holds the focus.
struct RemoteScrubbing: UIViewRepresentable {
    let isActive: Bool
    let onInput: (RemoteScrubInput) -> Void

    func makeUIView(context: Context) -> RecognizerHost {
        RecognizerHost()
    }

    func updateUIView(_ host: RecognizerHost, context: Context) {
        host.onInput = onInput
        host.isActive = isActive
    }

    static func dismantleUIView(_ host: RecognizerHost, coordinator: ()) {
        host.isActive = false
    }

    final class RecognizerHost: UIView, UIGestureRecognizerDelegate {
        var onInput: (RemoteScrubInput) -> Void = { _ in }
        /// Attached once when it turns on, detached once when it turns
        /// off. Re-attached on every SwiftUI update (each half second of
        /// playback, each move of the head), the slide was cancelled at its
        /// first step: a swipe only ever moved the clip that one step.
        var isActive = false {
            didSet { if isActive != oldValue { attach() } }
        }

        private lazy var slide: UIPanGestureRecognizer = {
            let pan = UIPanGestureRecognizer(target: self, action: #selector(slid))
            pan.allowedTouchTypes = [NSNumber(value: UITouch.TouchType.indirect.rawValue)]
            pan.delegate = self
            return pan
        }()
        private lazy var arrows: ArrowPressRecognizer = {
            let arrows = ArrowPressRecognizer(target: self, action: #selector(pressed))
            arrows.delegate = self
            return arrows
        }()
        private var holdTimer: Timer?

        override func didMoveToWindow() {
            super.didMoveToWindow()
            attach()
        }

        private func attach() {
            let recognizers: [UIGestureRecognizer] = [slide, arrows]
            recognizers.forEach { $0.view?.removeGestureRecognizer($0) }
            stopHolding()
            guard isActive, let window else { return }
            recognizers.forEach(window.addGestureRecognizer)
        }

        @objc private func slid(_ pan: UIPanGestureRecognizer) {
            switch pan.state {
            case .began, .changed:
                ActivityMonitor.shared.noteActivity()
                onInput(.slid(pan.translation(in: nil)))
            case .ended:
                onInput(.slideEnded)
            default:
                onInput(.slideCancelled)
            }
        }

        @objc private func pressed(_ arrows: ArrowPressRecognizer) {
            switch arrows.state {
            case .began:
                startHolding(arrows.direction)
            case .ended:
                stopHolding()
                onInput(.arrowReleased)
            default:
                stopHolding()
                onInput(.arrowReleased)
            }
        }

        /// Reports the held button at once (the 10 s jump), then many
        /// times a second, so the head runs smoothly.
        private func startHolding(_ direction: Int) {
            stopHolding()
            let downAt = Date()
            let report = { [weak self] in
                ActivityMonitor.shared.noteActivity()
                self?.onInput(.arrowHeld(direction, for: Date().timeIntervalSince(downAt)))
            }
            report()
            holdTimer = Timer.scheduledTimer(withTimeInterval: 1.0 / 30, repeats: true) { _ in
                MainActor.assumeIsolated { report() }
            }
        }

        private func stopHolding() {
            holdTimer?.invalidate()
            holdTimer = nil
        }

        // MARK: UIGestureRecognizerDelegate

        /// A slide across the bar scrubs; one up or down leaves the bar:
        /// the focus engine takes it.
        override func gestureRecognizerShouldBegin(_ recognizer: UIGestureRecognizer) -> Bool {
            guard recognizer === slide else { return true }
            let moved = slide.translation(in: nil)
            return abs(moved.x) >= abs(moved.y)
        }

        /// The touch surface's other recognizers, the focus engine's among
        /// them, wait until the slide is known not to scrub: otherwise the
        /// focus engine took the swipe first and the slide never began, or
        /// circling moved the focus off the bar. Recognizers of presses
        /// (the click that plays or pauses, held menus) never wait, and the
        /// window's activity recognizer only watches.
        func gestureRecognizer(
            _ recognizer: UIGestureRecognizer,
            shouldBeRequiredToFailBy other: UIGestureRecognizer
        ) -> Bool {
            recognizer === slide
                && other.allowedPressTypes.isEmpty
                && !(other is RemoteActivityRecognizer)
        }
    }
}

/// Left or right on the remote, down then up: a click on the edge of the
/// touch surface, or on the clickpad's ring.
final class ArrowPressRecognizer: UIGestureRecognizer {
    /// -1 for left, 1 for right.
    private(set) var direction = 0

    override init(target: Any?, action: Selector?) {
        super.init(target: target, action: action)
        allowedPressTypes = [
            NSNumber(value: UIPress.PressType.leftArrow.rawValue),
            NSNumber(value: UIPress.PressType.rightArrow.rawValue)
        ]
        allowedTouchTypes = []
    }

    override func pressesBegan(_ presses: Set<UIPress>, with event: UIPressesEvent) {
        guard state == .possible, let press = presses.first else { return }
        direction = press.type == .leftArrow ? -1 : 1
        state = .began
    }

    override func pressesEnded(_ presses: Set<UIPress>, with event: UIPressesEvent) {
        if state == .began || state == .changed { state = .ended }
    }

    override func pressesCancelled(_ presses: Set<UIPress>, with event: UIPressesEvent) {
        if state == .began || state == .changed { state = .cancelled }
    }
}
