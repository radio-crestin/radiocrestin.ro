import Foundation

/// The idle mode's settings, kept across launches: when the screensaver
/// starts, on every screen, and how often the background picture changes.
@MainActor
final class AmbientSettings: ObservableObject {
    /// Seconds without a press before the screensaver, on every screen;
    /// 0 turns it off.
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

    /// "Versuri pe ecranul de redare": the resting screen shows the heard
    /// song's lyrics as it is sung (`AmbientLyrics`); off, only a notice
    /// that the song has some.
    @Published var showsRestingLyrics: Bool {
        didSet { defaults.set(showsRestingLyrics, forKey: Keys.restingLyrics) }
    }

    static let verseChoices: [TimeInterval] = [0, 30, 60, 180, 300, 600, 900]

    static let screensaverChoices: [TimeInterval] = [0, 30, 60, 120, 300, 600, 900]
    static let pictureChoices: [TimeInterval] = [30, 60, 120, 300]

    private let defaults: UserDefaults

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
        screensaverDelay = defaults.object(forKey: Keys.screensaverDelay)
            as? TimeInterval ?? 300
        pictureInterval = defaults.object(forKey: Keys.pictureInterval)
            as? TimeInterval ?? 60
        verseDelay = defaults.object(forKey: Keys.verseDelay)
            as? TimeInterval ?? 60
        verseBackground = defaults.string(forKey: Keys.verseBackground)
            .flatMap(VerseBackground.init(rawValue:)) ?? .dayAndNight
        // On once for every TV as the switch moved into the Settings menu
        // (the user: "by default it should be enabled"), whatever the
        // button it was before had left.
        if !defaults.bool(forKey: Keys.restingLyricsInMenu) {
            defaults.set(true, forKey: Keys.restingLyricsInMenu)
            defaults.removeObject(forKey: Keys.restingLyrics)
        }
        showsRestingLyrics = defaults.object(forKey: Keys.restingLyrics) as? Bool ?? true
    }

    /// Settings' "Valori implicite".
    func resetToDefaults() {
        screensaverDelay = 300
        pictureInterval = 60
        verseDelay = 60
        verseBackground = .dayAndNight
        showsRestingLyrics = true
    }

    private enum Keys {
        static let screensaverDelay = "tv.screensaverDelay"
        static let pictureInterval = "tv.backgroundPictureInterval"
        static let verseDelay = "tv.verseDelay"
        static let verseBackground = "tv.verseBackground"
        static let restingLyrics = "tv.restingLyrics"
        static let restingLyricsInMenu = "tv.restingLyrics.inMenu"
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

/// The listener's settings back to their defaults: once, when the
/// defaults change (a stored choice kept an old default, such as a 60 s
/// screensaver), and from Settings' "Valori implicite". Favorites,
/// ratings and history stay.
enum SettingsDefaults {
    /// Raise it when a default changes, so every TV takes the new ones.
    static let version = 3
    static let keys = [
        "tv.seekMode",
        "tv.playerIdleDelay", "tv.screensaverDelay", "tv.backgroundPictureInterval",
        "tv.verseDelay", "tv.verseBackground", "tv.restingLyrics",
        "tv.dimsScreen", "tv.hasNightHours", "tv.nightStart", "tv.nightEnd", "tv.nightDim",
    ] + FireplaceSettings.Keys.all
    /// Choices without a default, which a new default leaves alone: only
    /// "Valori implicite" clears them. Among the keys, every raise of the
    /// version wiped the subtitles' language the listener had chosen.
    static let choiceKeys = [SubtitleMemory.key]
    private static let versionKey = "tv.settingsVersion"

    /// Before any state reads them: at launch.
    static func resetIfOutdated(_ defaults: UserDefaults = .standard) {
        guard defaults.integer(forKey: versionKey) < version else { return }
        keys.forEach(defaults.removeObject(forKey:))
        defaults.set(version, forKey: versionKey)
    }

    static func reset(_ defaults: UserDefaults = .standard) {
        (keys + choiceKeys).forEach(defaults.removeObject(forKey:))
    }
}

/// How a delay reads in Settings: "Oprit", "30 s", "1 min", "2 min".
enum DelayLabel {
    /// "21:00".
    static func hour(_ hour: Int) -> String { String(format: "%02d:00", hour) }

    static func text(_ seconds: TimeInterval) -> String {
        if seconds <= 0 { return "Niciodată" }
        if seconds < 60 { return "\(Int(seconds)) s" }
        return "\(Int(seconds / 60)) min"
    }
}

/// The night modes: the night hours (by default 21:00 to 06:00), when the
/// screen is dimmed and only night pictures show, set in Settings; and,
/// from the player's moon button (`NightModesSheet`): a sleep timer that
/// pauses the audio and turns the screen black; and the night hours,
/// which dim the resting screens.
@MainActor
final class NightModes: ObservableObject {
    static let sleepChoices: [TimeInterval] = [0, 900, 1800, 2700, 3600, 5400, 7200]
    static let startChoices = [19, 20, 21, 22, 23]
    static let endChoices = [5, 6, 7, 8]
    /// How dark the night hours make the screen: the black laid over it.
    static let dimLevels: [Double] = [0.25, 0.4, 0.55, 0.7]

    /// Kept across launches, as the other screen settings.
    @Published var hasNightHours: Bool {
        didSet { defaults.set(hasNightHours, forKey: Keys.hasNightHours); updateNightTime() }
    }
    @Published var nightStart: Int {
        didSet { defaults.set(nightStart, forKey: Keys.nightStart); updateNightTime() }
    }
    @Published var nightEnd: Int {
        didSet { defaults.set(nightEnd, forKey: Keys.nightEnd); updateNightTime() }
    }
    @Published var nightDim: Double {
        didSet { defaults.set(nightDim, forKey: Keys.nightDim) }
    }
    /// Within the night hours now (checked every minute).
    @Published private(set) var isNightTime = false
    /// The chosen sleep delay while its timer runs; 0 when off.
    @Published private(set) var sleepDelay: TimeInterval = 0
    @Published private(set) var sleepsAt: Date?
    /// The timer ran out: the audio paused and the screen is black until
    /// a press.
    @Published private(set) var isAsleep = false

    private var sleepTask: Task<Void, Never>?
    private var clock: Task<Void, Never>?
    private let defaults: UserDefaults

    private enum Keys {
        static let hasNightHours = "tv.hasNightHours"
        static let nightStart = "tv.nightStart"
        static let nightEnd = "tv.nightEnd"
        static let nightDim = "tv.nightDim"
    }

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
        hasNightHours = defaults.object(forKey: Keys.hasNightHours) as? Bool ?? true
        nightStart = defaults.object(forKey: Keys.nightStart) as? Int ?? 21
        nightEnd = defaults.object(forKey: Keys.nightEnd) as? Int ?? 6
        nightDim = defaults.object(forKey: Keys.nightDim) as? Double ?? 0.4
        updateNightTime()
        clock = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(for: .seconds(60))
                self?.updateNightTime()
            }
        }
    }

    /// Whether `hour` (0-23) falls in the night hours, which cross midnight.
    static func isNight(hour: Int, start: Int, end: Int) -> Bool {
        start > end ? (hour >= start || hour < end) : (hour >= start && hour < end)
    }

    private func updateNightTime(now: Date = Date()) {
        let hour = Calendar.current.component(.hour, from: now)
        let night = hasNightHours && Self.isNight(hour: hour, start: nightStart, end: nightEnd)
        if night != isNightTime { isNightTime = night }
    }

    func setSleep(after delay: TimeInterval) {
        sleepTask?.cancel()
        sleepDelay = delay
        sleepsAt = delay > 0 ? Date().addingTimeInterval(delay) : nil
        guard delay > 0 else { return }
        sleepTask = Task { [weak self] in
            try? await Task.sleep(for: .seconds(delay))
            guard !Task.isCancelled else { return }
            self?.fallAsleep()
        }
    }

    func wake() { isAsleep = false }

    /// Settings' "Valori implicite".
    func resetToDefaults() {
        hasNightHours = true
        nightStart = 21
        nightEnd = 6
        nightDim = 0.4
    }

    private func fallAsleep() {
        sleepDelay = 0
        sleepsAt = nil
        isAsleep = true
    }
}
