import Foundation

/// The fireplace (a looping video of a fire behind the screens, without a
/// sound), kept across launches.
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
    /// The fire shows.
    var burns: Bool { isAvailable && isOn }

    private let defaults: UserDefaults

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
        isAvailable = defaults.object(forKey: Keys.isAvailable) as? Bool ?? true
        isOn = defaults.object(forKey: Keys.isOn) as? Bool ?? false
        // The crackle's level, kept by versions that had one.
        defaults.removeObject(forKey: Keys.soundLevel)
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
    }

    /// Also cleared by `SettingsDefaults.reset`.
    enum Keys {
        static let isAvailable = "tv.fireplace"
        static let isOn = "tv.fireplaceOn"
        /// The crackle's level, gone with the crackle.
        static let soundLevel = "tv.fireplaceSound"
        static let all = [isAvailable, isOn, soundLevel]
    }
}
