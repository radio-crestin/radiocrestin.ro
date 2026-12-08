import XCTest
@testable import RadioCrestinTV

/// The fireplace: its settings, its crackle that follows the radio, and
/// the videos' list from the API.
@MainActor
final class FireplaceSettingsTests: XCTestCase {
    private func suite() -> UserDefaults {
        UserDefaults(suiteName: UUID().uuidString)!
    }

    func test_off_by_default_lit_once_turned_on_and_quiet() {
        let settings = FireplaceSettings(defaults: suite())
        XCTAssertFalse(settings.isAvailable)
        XCTAssertFalse(settings.burns)
        XCTAssertEqual(settings.soundLevel, .quiet)
    }

    func test_turning_it_on_in_settings_lights_the_fire_even_if_put_out_before() {
        let settings = FireplaceSettings(defaults: suite())
        settings.setAvailable(true)
        settings.toggle()
        XCTAssertFalse(settings.burns)

        settings.setAvailable(false)
        settings.setAvailable(true)

        XCTAssertTrue(settings.burns)
    }

    func test_the_corner_button_lights_and_puts_out_the_fire() {
        let settings = FireplaceSettings(defaults: suite())
        settings.setAvailable(true)
        settings.toggle()
        XCTAssertFalse(settings.burns)
        settings.toggle()
        XCTAssertTrue(settings.burns)
    }

    func test_choices_are_kept_for_the_next_launch() {
        let defaults = suite()
        let settings = FireplaceSettings(defaults: defaults)
        settings.setAvailable(true)
        settings.toggle()
        settings.soundLevel = .loud

        let next = FireplaceSettings(defaults: defaults)

        XCTAssertTrue(next.isAvailable)
        XCTAssertFalse(next.isOn)
        XCTAssertEqual(next.soundLevel, .loud)
    }

    func test_default_values_put_it_back_off_and_quiet() {
        let defaults = suite()
        let settings = FireplaceSettings(defaults: defaults)
        settings.setAvailable(true)
        settings.soundLevel = .medium

        SettingsDefaults.reset(defaults)
        let next = FireplaceSettings(defaults: defaults)
        settings.resetToDefaults()

        XCTAssertFalse(next.isAvailable)
        XCTAssertEqual(next.soundLevel, .quiet)
        XCTAssertFalse(settings.isAvailable)
        XCTAssertEqual(settings.soundLevel, .quiet)
    }

    func test_quiet_is_about_a_tenth_of_the_radio_and_each_level_louder() {
        XCTAssertEqual(FireplaceSoundLevel.off.share, 0)
        XCTAssertGreaterThanOrEqual(FireplaceSoundLevel.quiet.share, 0.10)
        XCTAssertLessThanOrEqual(FireplaceSoundLevel.quiet.share, 0.15)
        XCTAssertLessThan(FireplaceSoundLevel.quiet.share, FireplaceSoundLevel.medium.share)
        XCTAssertLessThan(FireplaceSoundLevel.medium.share, FireplaceSoundLevel.loud.share)
        XCTAssertLessThan(FireplaceSoundLevel.loud.share, 1)
    }

    func test_the_corner_button_says_what_burns_or_what_a_press_does() {
        XCTAssertEqual(FireplaceCornerButton<Int>.name(isOn: true), "Șemineu pornit")
        XCTAssertEqual(FireplaceCornerButton<Int>.name(isOn: false), "Pornește șemineul")
    }

    func test_focus_comes_back_to_play_when_the_fireplace_button_is_gone() {
        XCTAssertEqual(HomeControl.restored(.fireplace, hasButtons: true, hasScrubber: false,
                                            hasLyrics: false, hasFireplace: false), .play)
        XCTAssertEqual(HomeControl.restored(.fireplace, hasButtons: true, hasScrubber: false,
                                            hasLyrics: false, hasFireplace: true), .fireplace)
        XCTAssertTrue(HomeControl.fireplace.isInCorner)
    }
}

/// A player that only records what it is told.
@MainActor
private final class FakeSoundOutput: FireplaceSoundOutput {
    var volume: Float = 0
    private(set) var isPlaying = false
    private(set) var plays = 0

    func play() {
        isPlaying = true
        plays += 1
    }

    func pause() { isPlaying = false }
}

/// The crackle plays only while the radio is heard.
@MainActor
final class FireplaceMixerTests: XCTestCase {
    private var output: FakeSoundOutput!
    private var mixer: FireplaceMixer!

    override func setUp() async throws {
        output = FakeSoundOutput()
        mixer = FireplaceMixer(output: output, fadeDuration: 0)
        // The fire burns, its sound is here, the radio is heard.
        mixer.update {
            $0.fireBurns = true
            $0.hasSound = true
            $0.radioIsHeard = true
        }
    }

    private func assertSilent(file: StaticString = #filePath, line: UInt = #line) {
        XCTAssertFalse(output.isPlaying, file: file, line: line)
        XCTAssertEqual(output.volume, 0, file: file, line: line)
    }

    func test_plays_quietly_under_the_radio() {
        XCTAssertTrue(output.isPlaying)
        XCTAssertEqual(output.volume, FireplaceSoundLevel.quiet.share)
    }

    func test_is_a_share_of_the_radios_own_volume() {
        mixer.update { $0.radioVolume = 0.5 }
        XCTAssertEqual(output.volume, FireplaceSoundLevel.quiet.share * 0.5, accuracy: 0.0001)
    }

    func test_follows_the_radio_through_a_pause_and_a_resume() {
        mixer.update { $0.radioIsHeard = false }
        assertSilent()

        mixer.update { $0.radioIsHeard = true }

        XCTAssertTrue(output.isPlaying)
        XCTAssertEqual(output.volume, FireplaceSoundLevel.quiet.share)
    }

    func test_waits_while_the_radio_stalls_to_buffer_or_connects() {
        // A stall: the radio still "plays" but its audio does not move;
        // `Fireplace` then reports it not heard.
        mixer.update { $0.radioIsHeard = false }
        assertSilent()
        mixer.update { $0.radioIsHeard = true }
        XCTAssertTrue(output.isPlaying)
    }

    func test_stays_silent_while_nothing_plays() {
        let quiet = FakeSoundOutput()
        let mixer = FireplaceMixer(output: quiet, fadeDuration: 0)
        mixer.update {
            $0.fireBurns = true
            $0.hasSound = true
        }
        XCTAssertFalse(quiet.isPlaying)
        XCTAssertEqual(quiet.plays, 0)
    }

    func test_goes_out_with_the_fire() {
        mixer.update { $0.fireBurns = false }
        assertSilent()
    }

    func test_the_level_oprit_keeps_only_the_picture() {
        mixer.update { $0.level = .off }
        assertSilent()
    }

    func test_a_new_level_is_heard_at_once_without_a_restart() {
        mixer.update { $0.level = .loud }
        XCTAssertTrue(output.isPlaying)
        XCTAssertEqual(output.plays, 1)
        XCTAssertEqual(output.volume, FireplaceSoundLevel.loud.share)
    }

    func test_stops_when_the_app_leaves_the_screen_and_comes_back_with_it() {
        mixer.update { $0.isAppActive = false }
        assertSilent()

        mixer.update { $0.isAppActive = true }

        XCTAssertTrue(output.isPlaying)
    }

    func test_waits_for_its_sound_to_download() {
        let waiting = FakeSoundOutput()
        let mixer = FireplaceMixer(output: waiting, fadeDuration: 0)
        mixer.update {
            $0.fireBurns = true
            $0.radioIsHeard = true
        }
        XCTAssertFalse(waiting.isPlaying)

        mixer.update { $0.hasSound = true }

        XCTAssertTrue(waiting.isPlaying)
    }

    func test_fades_in_over_half_a_second_and_out_before_pausing() async throws {
        let output = FakeSoundOutput()
        let mixer = FireplaceMixer(output: output, fadeDuration: 0.2)
        mixer.update {
            $0.fireBurns = true
            $0.hasSound = true
            $0.radioIsHeard = true
        }
        XCTAssertTrue(output.isPlaying)
        XCTAssertLessThan(output.volume, FireplaceSoundLevel.quiet.share)
        try await waitUntil { output.volume == FireplaceSoundLevel.quiet.share }

        mixer.update { $0.radioIsHeard = false }
        XCTAssertTrue(output.isPlaying, "still fading out")
        try await waitUntil { !output.isPlaying }
        XCTAssertEqual(output.volume, 0)
    }

    func test_leaving_the_app_mid_fade_stops_at_once() {
        let output = FakeSoundOutput()
        let mixer = FireplaceMixer(output: output, fadeDuration: 0.5)
        mixer.update {
            $0.fireBurns = true
            $0.hasSound = true
            $0.radioIsHeard = true
        }
        mixer.update { $0.isAppActive = false }
        XCTAssertFalse(output.isPlaying)
        XCTAssertEqual(output.volume, 0)
    }

    func test_the_fade_curve_starts_and_ends_where_it_should() {
        XCTAssertEqual(FireplaceMixer.volume(from: 0, to: 0.2, progress: 0), 0)
        XCTAssertEqual(FireplaceMixer.volume(from: 0, to: 0.2, progress: 1), 0.2, accuracy: 0.0001)
        XCTAssertEqual(FireplaceMixer.volume(from: 0.2, to: 0, progress: 1), 0, accuracy: 0.0001)
        // Equal power: past the straight line halfway.
        XCTAssertGreaterThan(FireplaceMixer.volume(from: 0, to: 1, progress: 0.5), 0.5)
    }

    private func waitUntil(
        timeout: TimeInterval = 2,
        _ condition: () -> Bool
    ) async throws {
        let end = Date().addingTimeInterval(timeout)
        while !condition() {
            if Date() > end { return XCTFail("timed out") }
            try await Task.sleep(for: .milliseconds(20))
        }
    }
}

/// The list of videos from `/api/v1/background-videos/`, and the fire's
/// files kept on the Apple TV.
@MainActor
final class BackgroundVideoStoreTests: XCTestCase {
    private static let json = """
    {"videos": [
      {"id": 4, "slug": "rain", "title": "Ploaie", "kind": "rain",
       "video_url": "https://cdn.example.com/rain.mp4", "poster_url": "",
       "sound_url": "", "author": "", "source_url": ""},
      {"id": 1, "slug": "fireplace-hearth", "title": "Șemineu cu lemne",
       "kind": "fireplace", "video_url": "https://cdn.example.com/hearth.mp4",
       "poster_url": "https://cdn.example.com/hearth.jpg",
       "sound_url": "https://cdn.example.com/fire-crackle.m4a",
       "author": "dabatepatvideos",
       "source_url": "https://www.pexels.com/video/wood-burning-in-fireplace-11353677/"},
      {"id": 2, "slug": "fireplace-flames", "title": "Flăcări liniștite",
       "kind": "fireplace", "video_url": "https://cdn.example.com/flames.mp4",
       "poster_url": "", "sound_url": "", "author": "Rafael Visentainer",
       "source_url": ""}
    ]}
    """

    private func videos() throws -> [BackgroundVideoStore.Video] {
        try JSONDecoder().decode(
            BackgroundVideoStore.Envelope.self, from: Data(Self.json.utf8)
        ).videos
    }

    func test_decodes_the_apis_list() throws {
        let list = try videos()
        XCTAssertEqual(list.count, 3)
        let hearth = list[1]
        XCTAssertEqual(hearth.title, "Șemineu cu lemne")
        XCTAssertEqual(hearth.video?.absoluteString, "https://cdn.example.com/hearth.mp4")
        XCTAssertEqual(hearth.sound?.absoluteString, "https://cdn.example.com/fire-crackle.m4a")
        XCTAssertEqual(hearth.poster?.absoluteString, "https://cdn.example.com/hearth.jpg")
        XCTAssertEqual(hearth.sourceName, "Pexels")
    }

    func test_an_empty_sound_or_poster_is_none() throws {
        let flames = try videos()[2]
        XCTAssertNil(flames.sound)
        XCTAssertNil(flames.poster)
        XCTAssertNil(flames.sourceName)
    }

    func test_the_fireplace_is_the_lists_first_fireplace() throws {
        XCTAssertEqual(BackgroundVideoStore.firstFireplace(in: try videos())?.slug, "fireplace-hearth")
        XCTAssertNil(BackgroundVideoStore.firstFireplace(in: [try videos()[0]]))
    }

    private func store(
        defaults: UserDefaults,
        folder: URL,
        list: [BackgroundVideoStore.Video],
        downloads: Counter
    ) -> BackgroundVideoStore {
        BackgroundVideoStore(
            defaults: defaults,
            fetch: { list },
            download: { remote in
                downloads.urls.append(remote)
                let file = FileManager.default.temporaryDirectory
                    .appendingPathComponent(UUID().uuidString)
                try Data(remote.absoluteString.utf8).write(to: file)
                return file
            },
            folder: folder
        )
    }

    func test_downloads_the_fires_files_once_and_finds_them_at_the_next_launch() async throws {
        let defaults = UserDefaults(suiteName: UUID().uuidString)!
        let folder = FileManager.default.temporaryDirectory
            .appendingPathComponent(UUID().uuidString, isDirectory: true)
        defer { try? FileManager.default.removeItem(at: folder) }
        let downloads = Counter()
        let list = try videos()
        let first = store(defaults: defaults, folder: folder, list: list, downloads: downloads)

        await first.refresh()
        XCTAssertNil(first.videoFile, "nothing is downloaded before it is asked for")
        await first.prepareFiles()

        XCTAssertNotNil(first.videoFile)
        XCTAssertNotNil(first.soundFile)
        XCTAssertEqual(downloads.urls.map(\.lastPathComponent), ["hearth.mp4", "fire-crackle.m4a"])

        let next = store(defaults: defaults, folder: folder, list: list, downloads: downloads)
        XCTAssertEqual(next.fireplace?.slug, "fireplace-hearth", "the saved list")
        XCTAssertEqual(next.videoFile, first.videoFile)
        await next.prepareFiles()
        XCTAssertEqual(downloads.urls.count, 2)
    }

    func test_another_fireplace_replaces_the_old_files() async throws {
        let defaults = UserDefaults(suiteName: UUID().uuidString)!
        let folder = FileManager.default.temporaryDirectory
            .appendingPathComponent(UUID().uuidString, isDirectory: true)
        defer { try? FileManager.default.removeItem(at: folder) }
        let downloads = Counter()
        let first = store(defaults: defaults, folder: folder, list: try videos(), downloads: downloads)
        await first.refresh()
        await first.prepareFiles()
        let old = try XCTUnwrap(first.videoFile)

        let flamesFirst = Array(try videos().dropFirst(2))
        let next = store(defaults: defaults, folder: folder, list: flamesFirst, downloads: downloads)
        await next.refresh()
        await next.prepareFiles()

        XCTAssertEqual(next.fireplace?.slug, "fireplace-flames")
        XCTAssertNil(next.soundFile, "this one has no sound")
        XCTAssertEqual(next.videoFile?.lastPathComponent.hasSuffix("flames.mp4"), true)
        XCTAssertFalse(FileManager.default.fileExists(atPath: old.path))
    }
}

/// The downloads asked for, from the store's download closure.
private final class Counter: @unchecked Sendable {
    var urls: [URL] = []
}
