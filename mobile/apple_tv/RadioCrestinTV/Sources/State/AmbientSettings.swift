import Foundation

/// The idle mode's settings, kept across launches: when the player hides
/// its controls, when the home screen's screensaver starts, and how often
/// the background picture changes.
@MainActor
final class AmbientSettings: ObservableObject {
    /// Seconds without a press before the player shows only its picture,
    /// the song and the clock; 0 turns it off.
    @Published var playerIdleDelay: TimeInterval {
        didSet { defaults.set(playerIdleDelay, forKey: Keys.playerIdleDelay) }
    }
    /// Seconds without a press, while something plays, before the home
    /// screen's screensaver; 0 turns it off.
    @Published var screensaverDelay: TimeInterval {
        didSet { defaults.set(screensaverDelay, forKey: Keys.screensaverDelay) }
    }
    /// Seconds each background picture stays.
    @Published var pictureInterval: TimeInterval {
        didSet { defaults.set(pictureInterval, forKey: Keys.pictureInterval) }
    }

    static let playerIdleChoices: [TimeInterval] = [0, 15, 30, 60, 120]
    static let screensaverChoices: [TimeInterval] = [0, 60, 120, 300, 600, 900]
    static let pictureChoices: [TimeInterval] = [30, 60, 120, 300]

    private let defaults: UserDefaults

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
        playerIdleDelay = defaults.object(forKey: Keys.playerIdleDelay)
            as? TimeInterval ?? 30
        screensaverDelay = defaults.object(forKey: Keys.screensaverDelay)
            as? TimeInterval ?? 60
        pictureInterval = defaults.object(forKey: Keys.pictureInterval)
            as? TimeInterval ?? 60
    }

    private enum Keys {
        static let playerIdleDelay = "tv.playerIdleDelay"
        static let screensaverDelay = "tv.screensaverDelay"
        static let pictureInterval = "tv.backgroundPictureInterval"
    }
}

/// How a delay reads in Settings: "Oprit", "30 s", "1 min", "2 min".
enum DelayLabel {
    static func text(_ seconds: TimeInterval) -> String {
        if seconds <= 0 { return "Oprit" }
        if seconds < 60 { return "\(Int(seconds)) s" }
        return "\(Int(seconds / 60)) min"
    }
}
