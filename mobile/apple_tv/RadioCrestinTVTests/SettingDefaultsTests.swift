import XCTest
@testable import RadioCrestinTV

/// The settings' defaults from PostHog (`SettingDefaults`): each setting
/// follows its flag until the listener chooses, the phone's flag names
/// read the same way, and "Valori implicite" gives PostHog's default back.
@MainActor
final class SettingDefaultsTests: XCTestCase {
    private func freshDefaults(_ name: String = #function) -> UserDefaults {
        let defaults = UserDefaults(suiteName: name)!
        defaults.removePersistentDomain(forName: name)
        addTeardownBlock { defaults.removePersistentDomain(forName: name) }
        return defaults
    }

    // MARK: - The variants' names, as the phone reads them

    func test_variants_name_delays_hours_switches_and_choices() {
        let defaults = freshDefaults()
        SettingDefaults.adopt([
            "default-screensaver-delay": "10min",
            "default-verse-delay": "off",
            "default-picture-interval": "30s",
            "default-night-start": "22",
            "default-night-dim": "veryStrong",
            "default-resting-lyrics": "off",
            "default-verse-background": "anyPicture",
        ], in: defaults)

        XCTAssertEqual(AmbientSettings.screensaverDefault.value(in: defaults), 600)
        XCTAssertEqual(AmbientSettings.verseDelayDefault.value(in: defaults), 0)
        XCTAssertEqual(AmbientSettings.pictureDefault.value(in: defaults), 30)
        XCTAssertEqual(NightModes.nightStartDefault.value(in: defaults), 22)
        XCTAssertEqual(NightModes.nightDimDefault.value(in: defaults), 0.7)
        XCTAssertFalse(AmbientSettings.restingLyricsDefault.value(in: defaults))
        XCTAssertEqual(AmbientSettings.verseBackgroundDefault.value(in: defaults), .anyPicture)
    }

    func test_a_variant_that_names_no_choice_leaves_the_built_in_default() {
        let defaults = freshDefaults()
        SettingDefaults.adopt([
            "default-screensaver-delay": "7min",
            "default-night-end": "11",
            "default-station-sort": "rating",
        ], in: defaults)

        XCTAssertEqual(AmbientSettings.screensaverDefault.value(in: defaults), 300)
        XCTAssertEqual(NightModes.nightEndDefault.value(in: defaults), 6)
        XCTAssertEqual(StationSort.flagDefault.value(in: defaults), .recommended)
    }

    func test_delays_are_named_as_on_the_phone() {
        XCTAssertEqual(AmbientSettings.screensaverChoices.map(SettingDefaults.delayName),
                       ["off", "30s", "1min", "2min", "5min", "10min", "15min"])
    }

    // MARK: - Following the defaults

    func test_a_setting_never_chosen_follows_a_new_default_without_storing_it() {
        let defaults = freshDefaults()
        let ambient = AmbientSettings(defaults: defaults)
        let night = NightModes(defaults: defaults)
        let fireplace = FireplaceSettings(defaults: defaults)

        SettingDefaults.adopt([
            "default-screensaver-delay": "15min",
            "default-night-hours": "off",
            "default-fireplace-sound": "medium",
        ], in: defaults)

        XCTAssertEqual(ambient.screensaverDelay, 900)
        XCTAssertFalse(night.hasNightHours)
        XCTAssertEqual(fireplace.soundLevel, .medium)
        XCTAssertNil(defaults.object(forKey: "tv.screensaverDelay"),
                     "a default is not the listener's choice")
        XCTAssertNil(defaults.object(forKey: "tv.hasNightHours"))
        XCTAssertNil(defaults.object(forKey: "tv.fireplaceSound"))

        SettingDefaults.adopt([:], in: defaults)
        XCTAssertEqual(ambient.screensaverDelay, 300, "the flag off: the built-in again")
    }

    func test_the_listeners_choice_wins_over_a_new_default() {
        let defaults = freshDefaults()
        let ambient = AmbientSettings(defaults: defaults)
        ambient.screensaverDelay = 60

        SettingDefaults.adopt(["default-screensaver-delay": "15min"], in: defaults)

        XCTAssertEqual(ambient.screensaverDelay, 60)
        XCTAssertEqual(AmbientSettings(defaults: defaults).screensaverDelay, 60)
    }

    func test_the_defaults_apply_from_launch_once_seen() {
        let defaults = freshDefaults()
        SettingDefaults.adopt(["default-verse-delay": "5min"], in: defaults)

        XCTAssertEqual(AmbientSettings(defaults: defaults).verseDelay, 300)
    }

    func test_default_values_give_back_posthogs_default() {
        let defaults = freshDefaults()
        SettingDefaults.adopt([
            "default-night-start": "20",
            "default-fireplace-shown": "off",
        ], in: defaults)
        let night = NightModes(defaults: defaults)
        let fireplace = FireplaceSettings(defaults: defaults)
        night.nightStart = 23
        fireplace.setAvailable(true)

        night.resetToDefaults()
        fireplace.resetToDefaults()

        XCTAssertEqual(night.nightStart, 20)
        XCTAssertFalse(fireplace.isAvailable)
        XCTAssertNil(defaults.object(forKey: "tv.nightStart"))
    }

    // MARK: - The app's state: seek mode, order, layout, categories

    private func makeAppState(_ defaults: UserDefaults) -> AppState {
        addTeardownBlock { StubAPIProtocol.reset() }
        return AppState(
            repository: StubAPIProtocol.repository(),
            defaults: defaults,
            catalogCache: StationCatalogCache(fileURL: nil)
        )
    }

    func test_the_app_follows_the_phones_flags_until_the_listener_chooses() {
        let defaults = freshDefaults()
        SettingDefaults.adopt([
            "default-seek-mode": "fiveMinutes",
            "default-home-layout": "grid",
        ], in: defaults)
        let appState = makeAppState(defaults)

        XCTAssertEqual(appState.seekMode, .fiveMinutes)
        XCTAssertEqual(appState.homeDisplay.layout, .grid)
        XCTAssertEqual(appState.homeDisplay.categories, .all)

        SettingDefaults.adopt([
            "default-seek-mode": "instant",
            "default-home-categories": "forYouOnly",
            "default-station-sort": "alphabetical",
        ], in: defaults)

        XCTAssertEqual(appState.seekMode, .instant)
        XCTAssertEqual(appState.homeDisplay.layout, .rows)
        XCTAssertEqual(appState.homeDisplay.categories, .forYouOnly)
        XCTAssertEqual(appState.sortOption, .alphabetical)
        XCTAssertNil(defaults.object(forKey: "tv.seekMode"))
        XCTAssertNil(defaults.object(forKey: HomeDisplayStore.key))
        XCTAssertNil(defaults.object(forKey: "tv.sortOption"))
    }

    func test_the_listeners_layout_and_seek_mode_win_and_default_values_reset_only_the_seek_mode() {
        let defaults = freshDefaults()
        let appState = makeAppState(defaults)
        appState.seekMode = .instant
        appState.homeDisplay.layout = .grid

        SettingDefaults.adopt([
            "default-seek-mode": "fiveMinutes",
            "default-home-layout": "rows",
        ], in: defaults)
        XCTAssertEqual(appState.seekMode, .instant)
        XCTAssertEqual(appState.homeDisplay.layout, .grid)

        appState.resetToDefaults()
        XCTAssertEqual(appState.seekMode, .fiveMinutes)
        XCTAssertEqual(appState.homeDisplay.layout, .grid, "\"Aranjare\" stays")
    }
}
