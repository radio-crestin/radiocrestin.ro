import XCTest
@testable import RadioCrestinTV

/// The listener's subtitles choice is kept as a language, or off, and
/// each later video that has the language shows it.
final class SubtitleMemoryTests: XCTestCase {
    private typealias Track = SubtitleMemory.Track

    private let bipbop = [
        Track(language: "en", isSDH: true),
        Track(language: "fr", isSDH: true),
        Track(language: "es", isSDH: true),
        Track(language: "ja", isSDH: true),
    ]

    private func defaults() throws -> UserDefaults {
        let suite = "SubtitleMemoryTests.\(UUID().uuidString)"
        addTeardownBlock { UserDefaults().removePersistentDomain(forName: suite) }
        return try XCTUnwrap(UserDefaults(suiteName: suite))
    }

    func test_nothing_is_kept_until_the_listener_chooses() throws {
        let defaults = try defaults()

        XCTAssertNil(SubtitleMemory.saved(in: defaults))
        XCTAssertEqual(SubtitleMemory.decision(for: nil, among: bipbop), .systemChoice)
    }

    func test_a_language_chosen_is_kept_for_the_next_launch() throws {
        let defaults = try defaults()

        SubtitleMemory.save(.language("fr"), in: defaults)

        XCTAssertEqual(SubtitleMemory.saved(in: defaults), .language("fr"))
        XCTAssertEqual(defaults.string(forKey: "tv.subtitleLanguage"), "fr",
                       "the key and value older builds read")
    }

    func test_off_is_kept_as_off() throws {
        let defaults = try defaults()
        SubtitleMemory.save(.language("fr"), in: defaults)

        SubtitleMemory.save(.off, in: defaults)

        XCTAssertEqual(SubtitleMemory.saved(in: defaults), .off)
        XCTAssertEqual(SubtitleMemory.decision(for: .off, among: bipbop), .off)
    }

    func test_new_default_settings_keep_the_language_chosen() throws {
        let defaults = try defaults()
        SubtitleMemory.save(.language("fr"), in: defaults)

        SettingsDefaults.resetIfOutdated(defaults)

        XCTAssertEqual(SubtitleMemory.saved(in: defaults), .language("fr"))
    }

    func test_valori_implicite_forgets_the_language_chosen() throws {
        let defaults = try defaults()
        SubtitleMemory.save(.language("fr"), in: defaults)

        SettingsDefaults.reset(defaults)

        XCTAssertNil(SubtitleMemory.saved(in: defaults))
    }

    func test_the_next_video_shows_the_language_kept() {
        XCTAssertEqual(SubtitleMemory.decision(for: .language("fr"), among: bipbop), .show(1))
        XCTAssertEqual(SubtitleMemory.decision(for: .language("ja"), among: bipbop), .show(3))
    }

    func test_a_video_without_the_language_keeps_the_systems_choice() {
        XCTAssertEqual(SubtitleMemory.decision(for: .language("ro"), among: bipbop), .systemChoice)
        XCTAssertEqual(SubtitleMemory.decision(for: .language("fr"), among: []), .systemChoice)
    }

    func test_the_same_language_matches_whatever_its_region_or_code() {
        let tracks = [Track(language: "fr-CA", isSDH: false), Track(language: "en-US", isSDH: false)]

        XCTAssertEqual(SubtitleMemory.track(for: "en", among: tracks), 1)
        XCTAssertEqual(SubtitleMemory.track(for: "en-GB", among: tracks), 1)
        XCTAssertEqual(SubtitleMemory.track(for: "eng", among: tracks), 1)
        XCTAssertEqual(SubtitleMemory.track(for: "EN_us", among: tracks), 1)
        XCTAssertEqual(SubtitleMemory.track(for: "fr-FR", among: tracks), 0)
    }

    func test_the_same_tag_comes_before_another_region() {
        // Apple's Dolby Vision sample: two French, two Spanish.
        let tracks = [
            Track(language: "fr-FR", isSDH: false),
            Track(language: "fr-CA", isSDH: false),
        ]

        XCTAssertEqual(SubtitleMemory.track(for: "fr-CA", among: tracks), 1)
        XCTAssertEqual(SubtitleMemory.track(for: "fr-FR", among: tracks), 0)
    }

    func test_plain_subtitles_come_before_their_sdh() {
        // As Apple's Dolby Vision sample lists English: SDH first.
        let tracks = [
            Track(language: "en-US", isSDH: true),
            Track(language: "en-US", isSDH: false),
        ]

        XCTAssertEqual(SubtitleMemory.track(for: "en-US", among: tracks), 1)
        XCTAssertEqual(SubtitleMemory.track(for: "en", among: tracks), 1)
        XCTAssertEqual(SubtitleMemory.track(for: "en", among: [tracks[0]]), 0,
                       "SDH when it is the only one")
    }

    func test_a_track_without_a_language_never_matches() {
        XCTAssertNil(SubtitleMemory.track(for: "en", among: [Track(language: nil, isSDH: false)]))
    }
}
