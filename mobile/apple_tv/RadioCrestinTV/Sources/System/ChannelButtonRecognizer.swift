import UIKit

/// The channel buttons of a TV's own remote, which reach the Apple TV over
/// HDMI-CEC (or from a learned IR remote) as page up and page down: channel
/// up plays the next station, channel down the one before, as on Android
/// TV. They step as the player's buttons do, through a playlist's items
/// first (`PlaybackCoordinator.step(by:)`).
///
/// The Siri Remote has no such buttons. SwiftUI has no handler for them,
/// so a recognizer on the window sees them, whichever view has the focus.
/// While the screen rests, the press only wakes it, as every press does
/// (`RemoteActivityRecognizer`).
final class ChannelButtonRecognizer: UITapGestureRecognizer {
    /// +1 for channel up, -1 for channel down.
    let step: Int
    private let onPress: @MainActor (Int) -> Void

    init(step: Int, onPress: @escaping @MainActor (Int) -> Void) {
        self.step = step
        self.onPress = onPress
        super.init(target: nil, action: nil)
        let type: UIPress.PressType = step > 0 ? .pageUp : .pageDown
        allowedPressTypes = [NSNumber(value: type.rawValue)]
        addTarget(self, action: #selector(pressed))
    }

    @objc private func pressed() {
        MainActor.assumeIsolated { onPress(step) }
    }

    /// Adds channel up and down to every window of the app's scenes, once.
    @MainActor
    static func installOnAllWindows(onPress: @escaping @MainActor (Int) -> Void) {
        for case let scene as UIWindowScene in UIApplication.shared.connectedScenes {
            for window in scene.windows where !(window.gestureRecognizers ?? [])
                .contains(where: { $0 is ChannelButtonRecognizer }) {
                window.addGestureRecognizer(ChannelButtonRecognizer(step: 1, onPress: onPress))
                window.addGestureRecognizer(ChannelButtonRecognizer(step: -1, onPress: onPress))
            }
        }
    }
}
