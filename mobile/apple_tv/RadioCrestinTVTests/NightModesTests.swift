import XCTest
@testable import RadioCrestinTV

@MainActor
final class NightModesTests: XCTestCase {
    func test_night_hours_cross_midnight() {
        XCTAssertTrue(NightModes.isNight(hour: 21, start: 21, end: 6))
        XCTAssertTrue(NightModes.isNight(hour: 2, start: 21, end: 6))
        XCTAssertFalse(NightModes.isNight(hour: 6, start: 21, end: 6))
        XCTAssertFalse(NightModes.isNight(hour: 20, start: 21, end: 6))
    }

    func test_defaults_are_on_from_nine_to_six_and_medium() {
        let defaults = UserDefaults(suiteName: #function)!
        defaults.removePersistentDomain(forName: #function)
        let modes = NightModes(defaults: defaults)
        XCTAssertTrue(modes.hasNightHours)
        XCTAssertEqual(modes.nightStart, 21)
        XCTAssertEqual(modes.nightEnd, 6)
        XCTAssertEqual(modes.nightDim, 0.4)
        XCTAssertFalse(modes.dimsScreen)
    }

    func test_outdated_settings_go_back_to_defaults_once_and_keep_favorites() {
        let defaults = UserDefaults(suiteName: #function)!
        defaults.removePersistentDomain(forName: #function)
        defaults.set(60.0, forKey: "tv.screensaverDelay")
        defaults.set(["rve-sibiu"], forKey: "tv.favoriteSlugs")
        SettingsDefaults.resetIfOutdated(defaults)
        XCTAssertNil(defaults.object(forKey: "tv.screensaverDelay"))
        XCTAssertEqual(defaults.stringArray(forKey: "tv.favoriteSlugs"), ["rve-sibiu"])
        defaults.set(120.0, forKey: "tv.screensaverDelay")
        SettingsDefaults.resetIfOutdated(defaults)
        XCTAssertEqual(defaults.double(forKey: "tv.screensaverDelay"), 120)
    }

    func test_a_legal_page_reads_as_headings_paragraphs_and_items() {
        let html = """
        <h1>Termeni</h1><p>Ultima actualizare: 16 iulie 2026</p>
        <h2>Descrierea serviciului</h2>
        <p>Radio Creștin este un <strong>agregator</strong> &amp; gratuit.</p>
        <ul><li>Unu</li></ul><p>  </p>
        """
        let blocks = LegalBlock.parse(html: html)
        XCTAssertEqual(blocks.map(\.text), [
            "Ultima actualizare: 16 iulie 2026",
            "Descrierea serviciului",
            "Radio Creștin este un agregator & gratuit.",
            "• Unu",
        ])
        XCTAssertEqual(blocks.map(\.isHeading), [false, true, false, false])
    }
}
