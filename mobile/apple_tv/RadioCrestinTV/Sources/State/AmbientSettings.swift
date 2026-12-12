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

    /// Seconds without a press, while nothing plays, before the resting
    /// home screen shows the verse of the day; 0 turns it off.
    @Published var verseDelay: TimeInterval {
        didSet { defaults.set(verseDelay, forKey: Keys.verseDelay) }
    }
    /// The picture behind the verse.
    @Published var verseBackground: VerseBackground {
        didSet { defaults.set(verseBackground.rawValue, forKey: Keys.verseBackground) }
    }

    static let verseChoices: [TimeInterval] = [0, 180, 300, 600, 900]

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
        verseDelay = defaults.object(forKey: Keys.verseDelay)
            as? TimeInterval ?? 300
        verseBackground = defaults.string(forKey: Keys.verseBackground)
            .flatMap(VerseBackground.init(rawValue:)) ?? .dayAndNight
    }

    private enum Keys {
        static let playerIdleDelay = "tv.playerIdleDelay"
        static let screensaverDelay = "tv.screensaverDelay"
        static let pictureInterval = "tv.backgroundPictureInterval"
        static let verseDelay = "tv.verseDelay"
        static let verseBackground = "tv.verseBackground"
    }
}

/// The picture behind the verse of the day.
enum VerseBackground: String, CaseIterable, Identifiable {
    /// The pictures of the hour, as the screensaver: night ones after dusk.
    case dayAndNight
    /// Any of the pictures, whatever the hour.
    case anyPicture
    /// The picture chosen for the verse in the backend, or else the
    /// pictures of the hour.
    case versePicture

    var id: String { rawValue }

    var label: String {
        switch self {
        case .dayAndNight: "Zi și noapte"
        case .anyPicture: "Imagine aleatorie"
        case .versePicture: "Imaginea versetului"
        }
    }

    var explanation: String {
        switch self {
        case .dayAndNight: "După apus, Radio Creștin îți arată imagini de noapte."
        case .anyPicture: "Poate apărea orice imagine Radio Creștin, indiferent de oră."
        case .versePicture: "Vezi imaginea aleasă pentru versetul zilei, dacă există."
        }
    }
}

/// How a delay reads in Settings: "Oprit", "30 s", "1 min", "2 min".
enum DelayLabel {
    static func text(_ seconds: TimeInterval) -> String {
        if seconds <= 0 { return "Niciodată" }
        if seconds < 60 { return "\(Int(seconds)) s" }
        return "\(Int(seconds / 60)) min"
    }
}
