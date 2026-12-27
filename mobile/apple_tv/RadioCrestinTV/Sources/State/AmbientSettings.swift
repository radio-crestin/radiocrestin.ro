import Combine
import Foundation

/// The idle mode's settings, kept across launches: when the screensaver
/// starts, on every screen, and how often the background picture changes.
///
/// Each one is the listener's choice, or else its default from PostHog
/// (`SettingDefault`), followed as it changes.
@MainActor
final class AmbientSettings: ObservableObject {
    /// Seconds without a press before the screensaver, on every screen;
    /// 0 turns it off.
    @Published var screensaverDelay = AmbientSettings.screensaverDefault.builtIn {
        didSet { store(screensaverDelay, at: Keys.screensaverDelay) }
    }
    /// Seconds each background picture stays.
    @Published var pictureInterval = AmbientSettings.pictureDefault.builtIn {
        didSet { store(pictureInterval, at: Keys.pictureInterval) }
    }

    /// Seconds without a press, while nothing plays, before the resting
    /// home screen shows the verse of the day; 0 turns it off.
    @Published var verseDelay = AmbientSettings.verseDelayDefault.builtIn {
        didSet { store(verseDelay, at: Keys.verseDelay) }
    }
    /// The picture behind the verse.
    @Published var verseBackground = AmbientSettings.verseBackgroundDefault.builtIn {
        didSet { store(verseBackground.rawValue, at: Keys.verseBackground) }
    }

    /// "Versuri pe ecranul de redare": the resting screen shows the heard
    /// song's lyrics as it is sung (`AmbientLyrics`); off, only a notice
    /// that the song has some.
    @Published var showsRestingLyrics = AmbientSettings.restingLyricsDefault.builtIn {
        didSet { store(showsRestingLyrics, at: Keys.restingLyrics) }
    }

    static let verseChoices: [TimeInterval] = [0, 30, 60, 180, 300, 600, 900]

    static let screensaverChoices: [TimeInterval] = [0, 30, 60, 120, 300, 600, 900]
    static let pictureChoices: [TimeInterval] = [30, 60, 120, 300]

    // Each setting's default until the listener chooses: its PostHog
    // flag's, else the app's own. Android TV reads the same flags.

    /// "Pornește după": 5 min.
    static let screensaverDefault = SettingDefault(
        flagKey: "default-screensaver-delay", builtIn: 300, delays: screensaverChoices)
    /// "Schimbă imaginea de fundal": every minute.
    static let pictureDefault = SettingDefault(
        flagKey: "default-picture-interval", builtIn: 60, delays: pictureChoices)
    /// "Arată versetul": after 1 min.
    static let verseDelayDefault = SettingDefault(
        flagKey: "default-verse-delay", builtIn: 60, delays: verseChoices)
    /// The verse's "Fundal": the pictures of the hour.
    static let verseBackgroundDefault = SettingDefault(
        flagKey: "default-verse-background", builtIn: VerseBackground.dayAndNight)
    /// "Versuri pe ecranul de redare": on.
    static let restingLyricsDefault = SettingDefault(
        flagKey: "default-resting-lyrics", builtIn: true)

    private let defaults: UserDefaults
    /// While the defaults are applied: they are not the listener's choices.
    private var appliesDefaults = false
    private var defaultsWatch: AnyCancellable?

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
        // On once for every TV as the switch moved into the Settings menu
        // (the user: "by default it should be enabled"), whatever the
        // button it was before had left.
        if !defaults.bool(forKey: Keys.restingLyricsInMenu) {
            defaults.set(true, forKey: Keys.restingLyricsInMenu)
            defaults.removeObject(forKey: Keys.restingLyrics)
        }
        followDefaults()
        defaultsWatch = SettingDefaults.onChange(in: defaults) { [weak self] in
            self?.followDefaults()
        }
    }

    /// Settings' "Valori implicite": the choices go, the defaults come.
    func resetToDefaults() {
        Keys.choices.forEach(defaults.removeObject(forKey:))
        followDefaults()
    }

    /// The listener's choices, and the defaults where they made none.
    private func followDefaults() {
        appliesDefaults = true
        defer { appliesDefaults = false }
        screensaverDelay = Self.screensaverDefault.value(storedAt: Keys.screensaverDelay, in: defaults)
        pictureInterval = Self.pictureDefault.value(storedAt: Keys.pictureInterval, in: defaults)
        verseDelay = Self.verseDelayDefault.value(storedAt: Keys.verseDelay, in: defaults)
        verseBackground = Self.verseBackgroundDefault.value(storedAt: Keys.verseBackground, in: defaults)
        showsRestingLyrics = Self.restingLyricsDefault.value(storedAt: Keys.restingLyrics, in: defaults)
    }

    private func store(_ value: Any, at key: String) {
        guard !appliesDefaults else { return }
        defaults.set(value, forKey: key)
    }

    private enum Keys {
        static let screensaverDelay = "tv.screensaverDelay"
        static let pictureInterval = "tv.backgroundPictureInterval"
        static let verseDelay = "tv.verseDelay"
        static let verseBackground = "tv.verseBackground"
        static let restingLyrics = "tv.restingLyrics"
        static let restingLyricsInMenu = "tv.restingLyrics.inMenu"
        static let choices = [screensaverDelay, pictureInterval, verseDelay, verseBackground, restingLyrics]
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
    /// How dark the night hours make the screen: the black laid over it,
    /// by its flag variant, in Settings' order ("Ușoară", "Medie",
    /// "Puternică", "Foarte puternică").
    static let dimByVariant: KeyValuePairs<String, Double> = [
        "light": 0.25, "medium": 0.4, "strong": 0.55, "veryStrong": 0.7,
    ]
    static let dimLevels = dimByVariant.map(\.value)

    // Each setting's default until the listener chooses: its PostHog
    // flag's, else the app's own. Android TV reads the same flags.

    /// "Orele de noapte": on.
    static let nightHoursDefault = SettingDefault(flagKey: "default-night-hours", builtIn: true)
    /// "Începe la": 21:00.
    static let nightStartDefault = SettingDefault(
        flagKey: "default-night-start", builtIn: 21, hours: startChoices)
    /// "Se termină la": 06:00.
    static let nightEndDefault = SettingDefault(
        flagKey: "default-night-end", builtIn: 6, hours: endChoices)
    /// "Întunecare": medium.
    static let nightDimDefault = SettingDefault<Double>(flagKey: "default-night-dim", builtIn: 0.4) { variant in
        dimByVariant.first { $0.key == variant }?.value
    }

    /// Kept across launches, as the other screen settings: the listener's
    /// choices, or else the defaults from PostHog.
    @Published var hasNightHours = NightModes.nightHoursDefault.builtIn {
        didSet { store(hasNightHours, at: Keys.hasNightHours); updateNightTime() }
    }
    @Published var nightStart = NightModes.nightStartDefault.builtIn {
        didSet { store(nightStart, at: Keys.nightStart); updateNightTime() }
    }
    @Published var nightEnd = NightModes.nightEndDefault.builtIn {
        didSet { store(nightEnd, at: Keys.nightEnd); updateNightTime() }
    }
    @Published var nightDim = NightModes.nightDimDefault.builtIn {
        didSet { store(nightDim, at: Keys.nightDim) }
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
    /// While the defaults are applied: they are not the listener's choices.
    private var appliesDefaults = false
    private var defaultsWatch: AnyCancellable?

    private enum Keys {
        static let hasNightHours = "tv.hasNightHours"
        static let nightStart = "tv.nightStart"
        static let nightEnd = "tv.nightEnd"
        static let nightDim = "tv.nightDim"
        static let choices = [hasNightHours, nightStart, nightEnd, nightDim]
    }

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
        followDefaults()
        defaultsWatch = SettingDefaults.onChange(in: defaults) { [weak self] in
            self?.followDefaults()
        }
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

    /// Settings' "Valori implicite": the choices go, the defaults come.
    func resetToDefaults() {
        Keys.choices.forEach(defaults.removeObject(forKey:))
        followDefaults()
    }

    /// The listener's choices, and the defaults where they made none.
    private func followDefaults() {
        appliesDefaults = true
        defer { appliesDefaults = false }
        hasNightHours = Self.nightHoursDefault.value(storedAt: Keys.hasNightHours, in: defaults)
        nightStart = Self.nightStartDefault.value(storedAt: Keys.nightStart, in: defaults)
        nightEnd = Self.nightEndDefault.value(storedAt: Keys.nightEnd, in: defaults)
        nightDim = Self.nightDimDefault.value(storedAt: Keys.nightDim, in: defaults)
    }

    private func store(_ value: Any, at key: String) {
        guard !appliesDefaults else { return }
        defaults.set(value, forKey: key)
    }

    private func fallAsleep() {
        sleepDelay = 0
        sleepsAt = nil
        isAsleep = true
    }
}
