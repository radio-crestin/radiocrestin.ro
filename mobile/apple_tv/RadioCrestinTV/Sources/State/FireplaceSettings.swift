import Combine
import Foundation

/// How loud the fireplace's crackle plays under the radio: a share of the
/// radio's level. The crackle is mastered as loud as the stations
/// (-16 LUFS), so "Încet" plays about 12 dB under the radio: heard across
/// a room without clouding the music (the user: "make sure that the sound
/// is low enough to not make the audio sound bad"). At a tenth (-18 dB)
/// the user did not hear it at all ("i don't hear that cracking sound").
enum FireplaceSoundLevel: String, CaseIterable, Identifiable {
    case off, quiet, medium, loud

    var id: String { rawValue }

    /// The crackle's volume as a share of the radio's.
    var share: Float {
        switch self {
        case .off: 0
        case .quiet: 0.25
        case .medium: 0.4
        case .loud: 0.6
        }
    }

    var label: String {
        switch self {
        case .off: "Oprit"
        case .quiet: "Încet"
        case .medium: "Mediu"
        case .loud: "Tare"
        }
    }

    var explanation: String {
        switch self {
        case .off: "Doar imaginea focului, fără sunet."
        case .quiet: "Trosnetul focului, încet, sub radio."
        case .medium: "Focul se aude clar, radioul rămâne în față."
        case .loud: "Focul se aude aproape cât radioul."
        }
    }
}

/// The fireplace (a looping video of a fire behind the screens, with its
/// crackle under the radio), kept across launches.
///
/// A two-state button in the top right corner of the list and of the
/// station page lights the fire or puts it out (`isOn`): shown from the
/// first launch, the fire out until it is pressed. Settings' "Buton
/// șemineu" hides it, and the fire with it.
@MainActor
final class FireplaceSettings: ObservableObject {
    /// Settings' "Buton șemineu": the corner button shows. The listener's
    /// choice, or else the default from PostHog.
    @Published private(set) var isAvailable = FireplaceSettings.shownDefault.builtIn {
        didSet { store(isAvailable, at: Keys.isAvailable) }
    }
    /// The corner button: the fire burns. Out until it is pressed.
    @Published private(set) var isOn = false {
        didSet { store(isOn, at: Keys.isOn) }
    }
    /// Settings' "Sunet șemineu": the listener's choice, or else the
    /// default from PostHog.
    @Published var soundLevel = FireplaceSettings.soundDefault.builtIn {
        didSet { store(soundLevel.rawValue, at: Keys.soundLevel) }
    }

    /// The fire shows (and, with the radio playing, crackles).
    var burns: Bool { isAvailable && isOn }

    // Each setting's default until the listener chooses: its PostHog
    // flag's, else the app's own. Android TV reads the same flags.

    /// "Buton șemineu": shown.
    static let shownDefault = SettingDefault(flagKey: "default-fireplace-shown", builtIn: true)
    /// "Sunet șemineu": "Încet".
    static let soundDefault = SettingDefault(
        flagKey: "default-fireplace-sound", builtIn: FireplaceSoundLevel.quiet)

    private let defaults: UserDefaults
    /// While the defaults are applied: they are not the listener's choices.
    private var appliesDefaults = false
    private var defaultsWatch: AnyCancellable?

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
        followDefaults()
        defaultsWatch = SettingDefaults.onChange(in: defaults) { [weak self] in
            self?.followDefaults()
        }
    }

    /// Settings' "Buton șemineu": shown or hidden. The fire stays as the
    /// button left it.
    func setAvailable(_ available: Bool) {
        isAvailable = available
    }

    /// The corner button.
    func toggle() {
        isOn.toggle()
    }

    /// Settings' "Valori implicite": the choices go, the defaults come, and
    /// the fire is out.
    func resetToDefaults() {
        Keys.all.forEach(defaults.removeObject(forKey:))
        followDefaults()
    }

    /// The listener's choices, and the defaults where they made none.
    private func followDefaults() {
        appliesDefaults = true
        defer { appliesDefaults = false }
        isAvailable = Self.shownDefault.value(storedAt: Keys.isAvailable, in: defaults)
        isOn = defaults.object(forKey: Keys.isOn) as? Bool ?? false
        soundLevel = Self.soundDefault.value(storedAt: Keys.soundLevel, in: defaults)
    }

    private func store(_ value: Any, at key: String) {
        guard !appliesDefaults else { return }
        defaults.set(value, forKey: key)
    }

    /// Also cleared by `SettingsDefaults.reset`.
    enum Keys {
        static let isAvailable = "tv.fireplace"
        static let isOn = "tv.fireplaceOn"
        static let soundLevel = "tv.fireplaceSound"
        static let all = [isAvailable, isOn, soundLevel]
    }
}
