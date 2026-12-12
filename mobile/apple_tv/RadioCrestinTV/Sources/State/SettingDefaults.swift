import Combine
import Foundation
import PostHog

/// A setting's default until the listener chooses: its own PostHog flag's,
/// else the app's own.
///
/// The phone and Android TV apps read the same flags
/// (`lib/services/default_settings.dart`): one multivariate flag per
/// setting, tagged `default-settings`, each variant named after the value
/// it gives (`on`, `5min`, `21`, `grid`). A flag that is off or missing,
/// or a variant that names no value, leaves the built-in default.
///
/// A setting stores only the listener's choice: while it stores none, it
/// follows its default, also when the flag changes (`SettingDefaults`), and
/// "Valori implicite" removes the choices, which gives the defaults back.
struct SettingDefault<Value> {
    let flagKey: String
    let builtIn: Value
    /// The value a variant names, or nil.
    let parse: (String) -> Value?

    /// The default in force: the flag's last variant (`SettingDefaults`
    /// keeps it in `defaults`), else the built-in.
    func value(in defaults: UserDefaults) -> Value {
        SettingDefaults.variant(of: flagKey, in: defaults).flatMap(parse) ?? builtIn
    }

    /// The listener's choice stored under `key`, else the default.
    func value(storedAt key: String, in defaults: UserDefaults) -> Value {
        defaults.object(forKey: key) as? Value ?? value(in: defaults)
    }
}

extension SettingDefault where Value: RawRepresentable, Value.RawValue == String {
    /// A choice named by its raw value: `grid`, `dayAndNight`.
    init(flagKey: String, builtIn: Value) {
        self.init(flagKey: flagKey, builtIn: builtIn, parse: Value.init(rawValue:))
    }

    /// The listener's choice, stored as its raw value, else the default.
    func value(storedAt key: String, in defaults: UserDefaults) -> Value {
        defaults.string(forKey: key).flatMap(Value.init(rawValue:)) ?? value(in: defaults)
    }
}

extension SettingDefault where Value == Bool {
    /// On or off: `on`, `off`.
    init(flagKey: String, builtIn: Bool) {
        self.init(flagKey: flagKey, builtIn: builtIn) { ["on": true, "off": false][$0] }
    }
}

extension SettingDefault where Value == TimeInterval {
    /// A delay among `choices`: `off` (0), `30s`, `1min`, `15min`.
    init(flagKey: String, builtIn: TimeInterval, delays choices: [TimeInterval]) {
        self.init(flagKey: flagKey, builtIn: builtIn) { variant in
            choices.first { SettingDefaults.delayName($0) == variant }
        }
    }
}

extension SettingDefault where Value == Int {
    /// An hour among `hours`, by its number: `21`.
    init(flagKey: String, builtIn: Int, hours: [Int]) {
        self.init(flagKey: flagKey, builtIn: builtIn) { variant in
            hours.first { String($0) == variant }
        }
    }
}

/// The default-setting flags' last variants, kept in UserDefaults so the
/// defaults apply from launch, before PostHog has loaded its flags.
enum SettingDefaults {
    /// Posted, with the `UserDefaults` that keeps them as its object, when
    /// the defaults changed: each setting then follows them where the
    /// listener chose nothing.
    static let didChange = Notification.Name("SettingDefaults.didChange")

    private static let cacheKey = "tv.defaultSettingVariants"
    @MainActor private static var observer: NSObjectProtocol?

    /// Every default the Apple TV reads from PostHog.
    @MainActor static var flagKeys: [String] {
        [
            SeekMode.flagDefault.flagKey,
            StationSort.flagDefault.flagKey,
            HomeDisplay.layoutDefault.flagKey,
            HomeDisplay.categoriesDefault.flagKey,
            AmbientSettings.screensaverDefault.flagKey,
            AmbientSettings.pictureDefault.flagKey,
            AmbientSettings.verseDelayDefault.flagKey,
            AmbientSettings.verseBackgroundDefault.flagKey,
            AmbientSettings.restingLyricsDefault.flagKey,
            NightModes.nightHoursDefault.flagKey,
            NightModes.nightStartDefault.flagKey,
            NightModes.nightEndDefault.flagKey,
            NightModes.nightDimDefault.flagKey,
            FireplaceSettings.shownDefault.flagKey,
            FireplaceSettings.soundDefault.flagKey,
        ]
    }

    /// How a delay is named in a variant: `off`, `30s`, `5min`.
    static func delayName(_ seconds: TimeInterval) -> String {
        if seconds <= 0 { return "off" }
        if seconds < 60 { return "\(Int(seconds))s" }
        return "\(Int(seconds / 60))min"
    }

    /// Calls `change` each time the defaults kept in `defaults` change,
    /// until the subscription returned goes.
    static func onChange(
        in defaults: UserDefaults,
        _ change: @escaping @MainActor () -> Void
    ) -> AnyCancellable {
        // Posted on the main queue (`startObserving`, or a test).
        NotificationCenter.default.publisher(for: didChange, object: defaults)
            .sink { _ in MainActor.assumeIsolated(change) }
    }

    static func variant(of flagKey: String, in defaults: UserDefaults) -> String? {
        variants(in: defaults)[flagKey]
    }

    /// Keeps the flags' `variants`, by flag key (none for a flag off or
    /// missing), and tells the settings when they changed.
    static func adopt(_ variants: [String: String], in defaults: UserDefaults) {
        guard variants != self.variants(in: defaults) else { return }
        defaults.set(variants, forKey: cacheKey)
        NotificationCenter.default.post(name: didChange, object: defaults)
    }

    /// Reads every flag of `flagKeys` each time PostHog loads flags. Called
    /// once, after PostHog is set up.
    @MainActor static func startObserving() {
        guard observer == nil else { return }
        observer = NotificationCenter.default.addObserver(
            forName: PostHogSDK.didReceiveFeatureFlags,
            object: nil,
            queue: .main
        ) { _ in
            MainActor.assumeIsolated { adopt(liveVariants(), in: .standard) }
        }
    }

    @MainActor private static func liveVariants() -> [String: String] {
        var variants: [String: String] = [:]
        for key in flagKeys {
            let value = PostHogSDK.shared.getFeatureFlag(key, sendFeatureFlagEvent: false)
            // A multivariate flag that is on gives its variant's name.
            if let variant = value as? String { variants[key] = variant }
        }
        return variants
    }

    private static func variants(in defaults: UserDefaults) -> [String: String] {
        defaults.dictionary(forKey: cacheKey) as? [String: String] ?? [:]
    }
}
