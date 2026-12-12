import Combine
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
    /// Settings' "Buton șemineu": the corner button shows. The listener's
    /// choice, or else the default from PostHog.
    @Published private(set) var isAvailable = FireplaceSettings.shownDefault.builtIn {
        didSet { store(isAvailable, at: Keys.isAvailable) }
    }
    /// The corner button: the fire burns. Out until it is pressed.
    @Published private(set) var isOn = false {
        didSet { store(isOn, at: Keys.isOn) }
    }
    /// The fire shows.
    var burns: Bool { isAvailable && isOn }

    /// "Buton șemineu" until the listener chooses: PostHog's
    /// `default-fireplace-shown`, else shown. Android TV reads the same flag.
    static let shownDefault = SettingDefault(flagKey: "default-fireplace-shown", builtIn: true)

    private let defaults: UserDefaults
    /// While the defaults are applied: they are not the listener's choices.
    private var appliesDefaults = false
    private var defaultsWatch: AnyCancellable?

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
        // The crackle's level, kept by versions that had one.
        defaults.removeObject(forKey: Keys.soundLevel)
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
    }

    private func store(_ value: Any, at key: String) {
        guard !appliesDefaults else { return }
        defaults.set(value, forKey: key)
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
