import SwiftUI
import UIKit

/// The Siri Remote's touch surface and its left and right clicks, for the
/// progress bar in focus (`VodScrubber`), as in Apple's player: a swipe
/// moves the position as far as the thumb goes, and lifting it seeks
/// there; a click on the edge jumps 10 s.
///
/// SwiftUI's move command cannot tell a click from a swipe (both move
/// it), so the window's recognizers listen while the bar holds the focus.
struct RemoteScrubbing: UIViewRepresentable {
    let isActive: Bool
    /// The swipe so far, as a share of the touch surface's width
    /// (-1 … 1); nil when the thumb is lifted.
    let onSwipe: (CGFloat?) -> Void
    /// A click on the left (-1) or right (1) edge.
    let onClick: (Int) -> Void

    func makeUIView(context: Context) -> RecognizerHost {
        RecognizerHost()
    }

    func updateUIView(_ host: RecognizerHost, context: Context) {
        host.onSwipe = onSwipe
        host.onClick = onClick
        host.isActive = isActive
    }

    static func dismantleUIView(_ host: RecognizerHost, coordinator: ()) {
        host.isActive = false
    }

    final class RecognizerHost: UIView {
        var onSwipe: (CGFloat?) -> Void = { _ in }
        var onClick: (Int) -> Void = { _ in }
        var isActive = false { didSet { attach() } }

        /// The touch surface's width in the points a pan reports.
        private static let surfaceWidth: CGFloat = 1920

        private lazy var pan: UIPanGestureRecognizer = {
            let pan = UIPanGestureRecognizer(target: self, action: #selector(panned))
            pan.allowedTouchTypes = [NSNumber(value: UITouch.TouchType.indirect.rawValue)]
            pan.cancelsTouchesInView = false
            return pan
        }()
        private lazy var left = click(.leftArrow)
        private lazy var right = click(.rightArrow)

        override func didMoveToWindow() {
            super.didMoveToWindow()
            attach()
        }

        private func click(_ type: UIPress.PressType) -> UITapGestureRecognizer {
            let tap = UITapGestureRecognizer(target: self, action: #selector(clicked))
            tap.allowedPressTypes = [NSNumber(value: type.rawValue)]
            tap.allowedTouchTypes = []
            return tap
        }

        private func attach() {
            let recognizers = [pan, left, right]
            recognizers.forEach { $0.view?.removeGestureRecognizer($0) }
            guard isActive, let window else { return }
            recognizers.forEach(window.addGestureRecognizer)
        }

        @objc private func panned(_ pan: UIPanGestureRecognizer) {
            switch pan.state {
            case .began, .changed:
                let share = pan.translation(in: pan.view).x / Self.surfaceWidth
                onSwipe(max(-1, min(1, share)))
            default:
                onSwipe(nil)
            }
        }

        @objc private func clicked(_ tap: UITapGestureRecognizer) {
            onClick(tap === left ? -1 : 1)
        }
    }
}
