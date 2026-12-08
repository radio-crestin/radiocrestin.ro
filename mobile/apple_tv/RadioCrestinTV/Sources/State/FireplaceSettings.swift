import Foundation

/// How loud the fireplace's crackle plays under the radio: a share of the
/// radio's own level. The crackle is mastered as loud as the stations
/// (-16 LUFS), so "Încet" is about a tenth of what the radio sounds.
enum FireplaceSoundLevel: String, CaseIterable, Identifiable {
    case off, quiet, medium, loud

    var id: String { rawValue }

    /// The crackle's volume as a share of the radio's.
    var share: Float {
        switch self {
        case .off: 0
        case .quiet: 0.12
        case .medium: 0.25
        case .loud: 0.45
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
        case .quiet: "Un trosnet abia auzit sub radio."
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
    /// Settings' "Buton șemineu": the corner button shows. On by default.
    @Published private(set) var isAvailable: Bool {
        didSet { defaults.set(isAvailable, forKey: Keys.isAvailable) }
    }
    /// The corner button: the fire burns. Out until it is pressed.
    @Published private(set) var isOn: Bool {
        didSet { defaults.set(isOn, forKey: Keys.isOn) }
    }
    /// Settings' "Sunet șemineu".
    @Published var soundLevel: FireplaceSoundLevel {
        didSet { defaults.set(soundLevel.rawValue, forKey: Keys.soundLevel) }
    }

    /// The fire shows (and, with the radio playing, crackles).
    var burns: Bool { isAvailable && isOn }

    static let defaultSoundLevel: FireplaceSoundLevel = .quiet

    private let defaults: UserDefaults

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
        isAvailable = defaults.object(forKey: Keys.isAvailable) as? Bool ?? true
        isOn = defaults.object(forKey: Keys.isOn) as? Bool ?? false
        soundLevel = defaults.string(forKey: Keys.soundLevel)
            .flatMap(FireplaceSoundLevel.init(rawValue:)) ?? Self.defaultSoundLevel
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

    /// Settings' "Valori implicite".
    func resetToDefaults() {
        isAvailable = true
        isOn = false
        soundLevel = Self.defaultSoundLevel
    }

    /// Also cleared by `SettingsDefaults.reset`.
    enum Keys {
        static let isAvailable = "tv.fireplace"
        static let isOn = "tv.fireplaceOn"
        static let soundLevel = "tv.fireplaceSound"
        static let all = [isAvailable, isOn, soundLevel]
    }
}
